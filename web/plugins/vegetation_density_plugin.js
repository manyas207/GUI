import { createPlugin } from "../model_plugin.js";

export default createPlugin({
  id: "vegetation_density",

  presentation: {
    dashboard: "equity",
    choroplethField: "veg_density_mode",
    primaryMetricKeys: ["mean_ndvi"],

    runVerb: "Vegetation Density Analysis",
    runProgressStart: "Starting vegetation density analysis…",
    runProgressWorking: "Calculating vegetation density from Landsat B4 and B5…",

    barChartLabelProject: "Mean NDVI",
    barChartHeadingProject: "Mean NDVI by city",

    analysisLayerLabel: "Vegetation density map",
    legendLabel: "Vegetation Density",
    metricUnit: "",

    cardTitle: "Run vegetation density analysis",
    portfolioHint: "Upload Landsat Red Band B4 and NIR Band B5.",
    fileDropTitle: "Landsat B4 and B5",

    tractPopupMetricLabel: "Vegetation Density",
    tractDetailLabel: "Vegetation Density",
    chatAnalysisLabel: "vegetation density analysis",
  },

  choroplethField(city, layerId, appMode, analysisLayerId) {
    return "veg_density_mode";
  },

  usesLocalValueScale(field) {
    return false;
  },

  showsScaleControls(ctx) {
    return false;
  },

  renderLegend(ctx) {
    return {
      title: "Vegetation Density",
      low: "Low",
      high: "Dense",
      colorStops: ["#8c510a", "#f6e85f", "#7fc97f", "#1a9850"],
    };
  },

  choroplethFillPaint(field, valueRange, ctx) {
    return {
      "fill-color": [
        "match",
        ["to-string", ["get", "veg_density_mode"]],
        "1", "#8c510a",
        "2", "#f6e85f",
        "3", "#7fc97f",
        "4", "#1a9850",
        "#bdbdbd",
      ],
      "fill-opacity": 0.9,
    };
  },

  tractPopupMetric(props, field, layerLabel) {
    const cls = props.veg_density_mode;

    const labels = {
      1: "Non-vegetation",
      2: "Sparse vegetation",
      3: "Moderate vegetation",
      4: "Dense vegetation",
      "1": "Non-vegetation",
      "2": "Sparse vegetation",
      "3": "Moderate vegetation",
      "4": "Dense vegetation",
    };

    return `
      <div class="gf-tract-popup-metric">
        ${labels[cls] || "—"}
      </div>
      <div class="gf-tract-popup-metric-label">
        Vegetation Density
      </div>
    `;
  },

  tractDetailRow(props) {
    const cls = props.veg_density_mode;

    const labels = {
      1: "Non-vegetation",
      2: "Sparse vegetation",
      3: "Moderate vegetation",
      4: "Dense vegetation",
      "1": "Non-vegetation",
      "2": "Sparse vegetation",
      "3": "Moderate vegetation",
      "4": "Dense vegetation",
    };

    return ["Vegetation Density", labels[cls] || "—"];
  },

  keyQueries(ctx) {
    return [
      {
        label: "Dense vegetation areas",
        prompt: "Which areas have the highest vegetation density?",
        style: "gf-action-highlight",
      },
      {
        label: "Sparse vegetation areas",
        prompt: "Which areas have sparse vegetation?",
      },
      {
        label: "Vegetation summary",
        prompt: "Summarize the vegetation density analysis results.",
      },
    ];
  },
});