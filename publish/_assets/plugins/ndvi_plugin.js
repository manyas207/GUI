import { createPlugin } from "../model_plugin.js";

const NDVI_COLOR_STOPS = [
  "#1f78b4",
  "#8c510a",
  "#f6e85f",
  "#7fc97f",
  "#33a02c",
  "#006d2c",
];

function buildRangeInterpolate(valueExpr, range, colors) {
  const stops = colors.length;
  const expr = ["interpolate", ["linear"], valueExpr];
  for (let i = 0; i < stops; i += 1) {
    const t = stops === 1 ? 0 : i / (stops - 1);
    expr.push(range.min + t * (range.max - range.min));
    expr.push(colors[i]);
  }
  return expr;
}

export default createPlugin({
  id: "ndvi",

  presentation: {
    dashboard: "equity",
    choroplethField: "ndvi_mean",
    primaryMetricKeys: ["ndvi_mean", "tract_mean_ndvi"],
    runVerb: "NDVI Vegetation Analysis",
    runProgressStart: "Starting NDVI vegetation analysis…",
    runProgressWorking: "Calculating NDVI from Landsat Red Band B4 and NIR Band B5…",
    barChartLabelProject: "Mean NDVI",
    barChartHeadingProject: "Mean NDVI by city",
    analysisLayerLabel: "NDVI map",
    legendLabel: "NDVI",
    metricUnit: "",
    cardTitle: "Run NDVI vegetation analysis",
    portfolioHint: "Upload Landsat SR_B4 and SR_B5 from the same scene.",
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

  renderLegend({ field, tractLegendRange, pres, isAnalysisLayer }) {
    if (!isAnalysisLayer || field !== "ndvi_mean") return null;
    if (tractLegendRange) {
      return {
        title: `${pres.legendLabel || "NDVI"} (this city)`,
        low: tractLegendRange.actualMin.toFixed(2),
        high: tractLegendRange.actualMax.toFixed(2),
        colorStops: NDVI_COLOR_STOPS,
      };
    }
    return {
      title: pres.legendLabel || "NDVI",
      low: "Low vegetation",
      high: "High vegetation",
      colorStops: NDVI_COLOR_STOPS,
    };
  },

  choroplethFillPaint(field, valueRange, { isAnalysisLayer }) {
    if (!this.usesLocalValueScale(field) || !isAnalysisLayer) return null;

    const hasValue = ["all", ["has", field], ["!=", ["typeof", ["get", field]], "undefined"]];
    const value = ["to-number", ["get", field]];
    const range = valueRange || { min: 0.1, max: 0.55 };

    return {
      "fill-color": [
        "case",
        hasValue,
        buildRangeInterpolate(value, range, NDVI_COLOR_STOPS),
        "#d8dde3",
      ],
      "fill-opacity": ["case", hasValue, 0.9, 0.35],
    };
  },

  tractPopupMetric(props) {
    const value = props.ndvi_mean;
    const density = props.ndvi_density;

    return `
      <div class="gf-tract-popup-metric">
        ${value != null ? Number(value).toFixed(3) : "—"}
      </div>
      <div class="gf-tract-popup-metric-label">
        Mean NDVI${density ? ` · ${density}` : ""}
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
