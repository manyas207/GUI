import { createPlugin } from "../model_plugin.js";

export default createPlugin({
  id: "ndbi",

  presentation: {
    dashboard: "equity",
    choroplethField: "mean_ndbi",

    primaryMetricKeys: ["mean_ndbi", "dominant_builtup_class"],

    runVerb: "NDBI Analysis",
    runProgressStart: "Starting NDBI urban built-up analysis…",
    runProgressWorking: "Calculating NDBI from NIR Band B5 and SWIR Band B6…",

    barChartLabelProject: "Mean NDBI",
    barChartHeadingProject: "Mean NDBI by city",

    analysisLayerLabel: "NDBI map",
    legendLabel: "NDBI",
    metricUnit: "",

    cardTitle: "Run NDBI analysis",
    portfolioHint: "Upload NIR Band B5 and SWIR Band B6.",
    fileDropTitle: "Landsat/HLS B5 and B6",

    tractPopupMetricLabel: "Mean NDBI",
    tractDetailLabel: "Mean NDBI",
    chatAnalysisLabel: "NDBI built-up analysis",

    emptyProjectHint:
      "No cities in this project. Upload NIR Band B5 and SWIR Band B6 to run NDBI built-up analysis.",
  },

  choroplethField() {
    return "mean_ndbi";
  },

  usesLocalValueScale(field) {
    return field === "mean_ndbi";
  },

  showsScaleControls(ctx) {
    return false;
  },

  renderLegend() {
    return {
      title: "NDBI",
      low: "Low built-up",
      high: "High built-up",
      colorStops: [
        "#2ca25f",
        "#f6e85f",
        "#fdae61",
        "#d7191c",
      ],
    };
  },

  choroplethFillPaint(field, valueRange, ctx) {
    return {
      "fill-color": [
        "step",
        ["coalesce", ["to-number", ["get", field]], -999],

        "#2ca25f",
        -0.05, "#f6e85f",
        0.05, "#fdae61",
        0.15, "#d7191c",
      ],
      "fill-opacity": 0.88,
    };
  },

  tractPopupMetric(props) {
    const value = props.mean_ndbi;

    return `
      <div class="gf-tract-popup-metric">
        ${value != null ? Number(value).toFixed(3) : "—"}
      </div>
      <div class="gf-tract-popup-metric-label">
        Mean NDBI
      </div>
    `;
  },

  tractDetailRow(props) {
    return [
      "Mean NDBI",
      props.mean_ndbi != null ? Number(props.mean_ndbi).toFixed(3) : "—",
    ];
  },

  keyQueries() {
    return [
      {
        label: "High built-up areas",
        prompt: "Which areas have the highest NDBI values?",
        style: "gf-action-highlight",
      },
      {
        label: "Low built-up areas",
        prompt: "Which areas have the lowest NDBI values?",
      },
      {
        label: "Built-up summary",
        prompt: "Summarize the NDBI built-up analysis results.",
      },
    ];
  },
});