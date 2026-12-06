"use strict";

function renderCharts(dashboard) {
  const source = dashboard.querySelector("template[data-chart-data]");
  if (!source || typeof Chart === "undefined") return;

  const data = JSON.parse(source.content.textContent);
  const colors = getComputedStyle(dashboard);
  const color = (token) => colors.getPropertyValue(token).trim();
  const series = [
    { key: "indoor", label: "Inside", color: color("--blue"), dash: [] },
    { key: "outdoor", label: "Outside", color: color("--outside"), dash: [5, 4] },
  ];

  for (const canvas of dashboard.querySelectorAll("canvas[data-chart]")) {
    if (Chart.getChart(canvas)) continue;
    const kind = canvas.dataset.chart;
    const unit = kind === "temperature" ? "°F" : "%";
    const datasets = series.map((entry) => ({
      label: entry.label,
      data: data[entry.key][kind],
      borderColor: entry.color,
      backgroundColor: entry.color,
      borderDash: entry.dash,
      borderWidth: 2,
      // Isolated observations still show when adjacent intervals have no data.
      pointRadius: (context) => {
        const values = context.dataset.data;
        const index = context.dataIndex;
        return values[index - 1] == null && values[index + 1] == null ? 3 : 0;
      },
      pointHoverRadius: 4,
      spanGaps: false,
    }));

    canvas.parentElement.hidden = false;
    new Chart(canvas, {
      type: "line",
      data: { labels: data.labels, datasets },
      options: {
        maintainAspectRatio: false,
        animation: false,
        color: color("--muted"),
        interaction: { mode: "index", intersect: false },
        scales: {
          x: {
            grid: { display: false },
            ticks: {
              maxTicksLimit: 6,
              maxRotation: 0,
              callback: (value) => data.shortLabels[value],
            },
          },
          y: {
            grid: { color: color("--border") },
            suggestedMin: kind === "humidity" ? 0 : undefined,
            suggestedMax: kind === "humidity" ? 100 : undefined,
            ticks: { maxTicksLimit: 6, callback: (value) => `${value}${unit}` },
          },
        },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label(context) {
                const mean = `${context.dataset.label} ${context.parsed.y.toFixed(1)}${unit}`;
                if (kind !== "temperature") return mean;
                const values = data[series[context.datasetIndex].key];
                const low = values.minimum[context.dataIndex];
                const high = values.maximum[context.dataIndex];
                return low === high ? mean : `${mean} (${low.toFixed(1)}–${high.toFixed(1)}${unit})`;
              },
            },
          },
        },
      },
    });
  }
}

let restoreFocusId;

document.addEventListener("DOMContentLoaded", () => {
  const dashboard = document.getElementById("dashboard");
  if (dashboard) renderCharts(dashboard);
});

document.body.addEventListener("htmx:beforeRequest", (event) => {
  const control = event.detail.elt;
  if (!control.closest("#dashboard")) return;
  restoreFocusId = control.matches("[id]:focus-visible") ? control.id : undefined;
  const error = document.querySelector("#dashboard .request-error");
  if (error) error.hidden = true;
});

document.body.addEventListener("htmx:beforeCleanupElement", (event) => {
  if (typeof Chart !== "undefined" && event.detail.elt.matches("canvas[data-chart]")) {
    Chart.getChart(event.detail.elt)?.destroy();
  }
});

document.body.addEventListener("htmx:afterSwap", () => {
  const dashboard = document.getElementById("dashboard");
  if (dashboard) renderCharts(dashboard);
  if (restoreFocusId) document.getElementById(restoreFocusId)?.focus();
  restoreFocusId = undefined;
});

for (const eventName of ["htmx:responseError", "htmx:sendError", "htmx:timeout"]) {
  document.body.addEventListener(eventName, (event) => {
    if (!event.detail.elt.closest("#dashboard")) return;
    const error = document.querySelector("#dashboard .request-error");
    if (error) error.hidden = false;
  });
}
