import { createPlugin } from "../model_plugin.js";

export default createPlugin({
  id: "unsupervised",

  presentation: {
    dashboard: "equity",

    choroplethField: "cluster_id",

    primaryMetricKeys: [
      "unsup_dominant_cluster",
      "unsup_dominant_percent",
    ],

    runVerb: "Unsupervised Classification",

    runProgressStart:
      "Starting unsupervised K-Means classification...",

    runProgressWorking:
      "Classifying stacked image and generating clusters...",

    analysisLayerLabel: "Unsupervised Clusters",

    legendLabel: "Cluster ID",

    cardTitle: "Run Unsupervised Classification",

    portfolioHint:
      "Upload one stacked multispectral GeoTIFF.",

    fileDropTitle:
      "Stacked GeoTIFF",

    tractPopupMetricLabel: "Cluster ID",

    tractDetailLabel: "Cluster ID",

    chatAnalysisLabel:
      "unsupervised classification",
  },

  choroplethField() {
    return "cluster_id";
  },

  choroplethFillPaint() {
    return {
      "fill-color": [
        "match",
        ["to-number", ["get", "cluster_id"]],

        1, "#2b83ba",
        2, "#4daf4a",
        3, "#ffff33",
        4, "#ff7f00",
        5, "#d7191c",

        "#808080"
      ],

      "fill-opacity": 0.85
    };
  },

  tractPopupMetric(props) {
    return `
      <div class="gf-tract-popup-metric">
        ${props.cluster_id ?? "-"}
      </div>
      <div class="gf-tract-popup-metric-label">
        Cluster ID
      </div>
    `;
  },

  tractDetailRow(props) {
    return [
      "Cluster ID",
      props.cluster_id ?? "-"
    ];
  },

  keyQueries() {
    return [
      {
        label: "Cluster summary",
        prompt:
          "Summarize the cluster distribution.",
        style: "gf-action-highlight",
      },

      {
        label: "Largest cluster",
        prompt:
          "Which cluster covers the largest area?",
      },

      {
        label: "Interpret clusters",
        prompt:
          "Interpret the clusters based on spectral similarity.",
      },
    ];
  },
});