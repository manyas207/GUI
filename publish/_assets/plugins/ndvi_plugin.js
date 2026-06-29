import { createPlugin } from "../model_plugin.js";

export default createPlugin({
  id: "ndvi",

  presentation: {
    dashboard: "equity",
    choroplethField: "ndvi_mean",

    primaryMetricKeys: ["ndvi_mean"],

    runVerb: "NDVI Vegetation Analysis",
    runProgressStart: "Starting NDVI vegetation analysis…",
    runProgressWorking: "Calculating NDVI from Landsat Red Band B4 and NIR Band B5…",

    barChartLabelProject: "Mean NDVI",
    barChartHeadingProject: "Mean NDVI by city",

    analysisLayerLabel: "NDVI map",
    legendLabel: "NDVI",
    metricUnit: "",

    cardTitle: "Run NDVI vegetation analysis",
    portfolioHint: "Upload Landsat Red Band B4 and NIR Band B5.",
    fileDropTitle: "Landsat B4 and B5",

    tractPopupMetricLabel: "Mean NDVI",
    tractDetailLabel: "Mean NDVI",
    chatAnalysisLabel: "NDVI vegetation analysis",

    emptyProjectHint:
      "No cities in this project. Upload Landsat B4 and B5 to run NDVI vegetation analysis.",
  },

  choroplethField() {
    return "ndvi_mean";
  },

  usesLocalValueScale(field) {
    return field === "ndvi_mean";
  },

  renderLegend() {
    return {
      title: "NDVI",
      low: "Low vegetation",
      high: "High vegetation",
      colorStops: [
        "#1f78b4", // Water / very low NDVI
        "#8c510a", // Bare soil / non-vegetation
        "#f6e85f", // Sparse vegetation
        "#7fc97f", // Moderate vegetation
        "#1a9850", // High vegetation
      ],
    };
  },

choroplethFillPaint(field) {
  return {
    "fill-color": [
      "step",
      ["coalesce", ["to-number", ["get", field]], 0],

      "#1f78b4",   // < 0.18
      0.18, "#8c510a",   // 0.18–0.25
      0.25, "#f6e85f",   // 0.25–0.30
      0.30, "#7fc97f",   // 0.30–0.35
      0.35, "#33a02c",   // 0.35–0.40
      0.40, "#006d2c"    // > 0.40
    ],
    "fill-opacity": 0.90,
  };
},

  tractPopupMetric(props) {
    const value = props.ndvi_mean;

    return `
      <div class="gf-tract-popup-metric">
        ${value != null ? Number(value).toFixed(3) : "—"}
      </div>
      <div class="gf-tract-popup-metric-label">
        Mean NDVI
      </div>
    `;
  },

  tractDetailRow(props) {
    return [
      "Mean NDVI",
      props.ndvi_mean != null ? Number(props.ndvi_mean).toFixed(3) : "—",
    ];
  },

  keyQueries() {
    return [
      {
        label: "Highest NDVI areas",
        prompt: "Which areas have the highest NDVI values?",
        style: "gf-action-highlight",
      },
      {
        label: "Low vegetation areas",
        prompt: "Which areas have the lowest vegetation based on NDVI?",
      },
      {
        label: "Vegetation summary",
        prompt: "Summarize the NDVI vegetation analysis results.",
      },
    ];
  },
});