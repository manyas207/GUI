/**
 * Urban Heat & Equity GUI Frame — shared state, DOM refs, and bootstrap helpers.
 */
(function () {
  const gf = (window.GfFrame = window.GfFrame || {});
  gf.adapter = window.DashboardAdapter;

  const ANALYSIS_LAYER_ID = "analysis";
  const LAYER_ORDER = [ANALYSIS_LAYER_ID, "density", "income", "ethnicity", "tracts"];
  const CHOROPLETH_LAYER_IDS = LAYER_ORDER;

  const LAYER_FIELDS = {
    density: "population_density_per_km2",
    income: "median_income_usd",
    ethnicity: "hispanic_pct",
    tracts: null,
  };

  gf.ANALYSIS_LAYER_ID = ANALYSIS_LAYER_ID;
  gf.LAYER_ORDER = LAYER_ORDER;
  gf.CHOROPLETH_LAYER_IDS = CHOROPLETH_LAYER_IDS;
  gf.LAYER_FIELDS = LAYER_FIELDS;

  gf.state = {
    params: new URLSearchParams(window.location.search),
    appMode: window.GF_PUBLISHED_MODE ? "published" : "project",
    projectId: null,
    projectData: null,
    projectModelId: "lst",
    adapterModelsPromise: null,
    projectCityList: [],
    chatSeed: null,
    activeCityIndex: 0,
    cityLayersData: null,
    tractGeojsonCache: { token: null, data: null },
    chatMessages: [
      {
        role: "assistant",
        text: "Welcome! Select a city, hover tracts for details, or click a tract to zoom in.",
      },
    ],
    chatProjectId: null,
    chatLoading: false,
    projectGeojsonCache: {},
    projectLstRangeCache: null,
    tractLegendRange: null,
    lstScaleMode: (() => {
      const stored = localStorage.getItem("gf_lst_scale_mode");
      if (stored === "project" || stored === "fixed") return "project";
      return "local";
    })(),
    map: null,
    mapReady: false,
    popup: null,
    workerConfigured: false,
    hoveredTractId: null,
    tractInteractionsBound: false,
    uiWired: false,
    dataLoaded: false,
  };

  gf.dom = {
    cityListEl: document.getElementById("gfCityList"),
    barChartEl: document.getElementById("gfBarChart"),
    cityGridEl: document.getElementById("gfCityGrid"),
    mapOverlayEl: document.getElementById("gfMapOverlay"),
    mapLoadingEl: document.getElementById("gfMapLoading"),
    mapViewportEl: document.getElementById("gfMapViewport"),
    mapContainerEl: document.getElementById("gfMapLibre"),
    mapEmptyEl: document.getElementById("gfMapEmpty"),
    mapWarningEl: document.getElementById("gfMapWarning"),
    chatPanelEl: document.getElementById("gfPanelChat"),
    keyQueriesEl: document.getElementById("gfKeyQueries"),
    queryInputEl: document.getElementById("gfQueryInput"),
    queryInputLabelEl: document.querySelector('label[for="gfQueryInput"]'),
    sendBtnEl: document.getElementById("gfSendBtn"),
    legendTitleEl: document.getElementById("gfLegendTitle"),
    legendLowEl: document.getElementById("gfLegendLow"),
    legendHighEl: document.getElementById("gfLegendHigh"),
    legendBarEl: document.querySelector(".gf-legend-bar"),
    lstScaleWrapEl: document.getElementById("gfLstScaleWrap"),
    projectBadgeEl: document.getElementById("gfProjectBadge"),
    cityCountBadgeEl: document.getElementById("gfCityCountBadge"),
    layerAnalysisLabelEl: document.getElementById("gfLayerAnalysisLabel"),
    topbarTitleEl: document.getElementById("gfTopbarTitle"),
    topbarSubtitleEl: document.getElementById("gfTopbarSubtitle"),
  };

  function isProjectMode() {
    const mode = gf.state.appMode;
    return mode === "project" || mode === "published";
  }

  function ensureAdapterModels() {
    const { adapter } = gf;
    const { state } = gf;
    if (!adapter) return Promise.resolve();
    if (!state.adapterModelsPromise) state.adapterModelsPromise = adapter.fetchModels().catch(() => null);
    return state.adapterModelsPromise;
  }

  function activeProjectModelId(city) {
    const { adapter, state } = gf;
    return adapter?.resolveProjectModelId(state.projectData, city) || state.projectModelId || "lst";
  }

  function modelPresentation(modelId) {
    const { adapter } = gf;
    return adapter?.getPresentation(modelId) || {
      dashboard: "equity",
      analysisLayerId: ANALYSIS_LAYER_ID,
      choroplethField: "lst_mean_C",
      legendLabel: "LST",
      barChartLabelProject: "Mean LST (°C)",
    };
  }

  function isEquityDashboard(modelId) {
    return modelPresentation(modelId).dashboard === "equity";
  }

  function keyQueriesForState(modelId) {
    const { state, adapter } = gf;
    return (
      adapter?.keyQueries(modelId, {
        appMode: state.appMode,
        modelId,
      }) || []
    );
  }

  function isGlobalCity(city) {
    if (!city) return false;
    const entry = gf.state.projectData?.cities?.[city.key] || city;
    const geocode = entry.geocode || city.geocode;
    return geocode?.region === "global";
  }

  function renderKeyQueries(modelId) {
    const { keyQueriesEl } = gf.dom;
    if (!keyQueriesEl) return;
    const city = getCities()[gf.state.activeCityIndex];
    const global = isGlobalCity(city);
    const queries = keyQueriesForState(modelId).filter((item) => {
      if (!global) return true;
      const label = (item.label || "").toLowerCase();
      const prompt = (item.prompt || "").toLowerCase();
      if (label.includes("equity") || label.includes("income") || label.includes("population")) {
        return false;
      }
      if (
        prompt.includes("census") ||
        prompt.includes("income") ||
        prompt.includes("population") ||
        prompt.includes("equity") ||
        prompt.includes("demographic")
      ) {
        return false;
      }
      return true;
    });
    keyQueriesEl.innerHTML = "";
    queries.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `gf-action-btn${item.style ? ` ${item.style}` : ""}`;
      btn.dataset.gfPrompt = item.prompt;
      btn.textContent = item.label;
      keyQueriesEl.appendChild(btn);
    });
  }

  function projectPrimaryMetric(city) {
    if (!city) return null;
    return gf.adapter?.cityPrimaryValue(city, activeProjectModelId(city)) ?? null;
  }

  function applyDashboardShell(modelId) {
    const { adapter, state, dom } = gf;
    const pres = modelPresentation(modelId);
    const spec = adapter?.getModelSpec(modelId);
    const equity = pres.dashboard === "equity";
    const gfApp = document.querySelector(".gf-app");
    gfApp?.classList.toggle("gf-dashboard-equity", equity);
    gfApp?.classList.toggle("gf-dashboard-raster", !equity);

    if (dom.layerAnalysisLabelEl) {
      dom.layerAnalysisLabelEl.textContent =
        pres.heatmapLayerLabel || `${pres.legendLabel || "Analysis"} heatmap`;
    }

    if (isProjectMode()) {
      if (dom.topbarTitleEl) {
        dom.topbarTitleEl.textContent =
          state.projectData?.name || pres.dashboardTitle || `${spec?.label || "Analysis"} Dashboard`;
      }
      if (dom.topbarSubtitleEl) {
        dom.topbarSubtitleEl.textContent =
          state.appMode === "published"
            ? "Published static dashboard"
            : pres.dashboardSubtitle || `${spec?.label || "Analysis"} + Population + Census`;
      }
    }

    if (dom.queryInputEl && pres.queryPlaceholder) {
      dom.queryInputEl.placeholder = pres.queryPlaceholder;
    }
    if (dom.queryInputLabelEl && pres.queryAriaLabel) {
      dom.queryInputLabelEl.textContent = pres.queryAriaLabel;
    }

    document.querySelectorAll(".gf-action-equity").forEach((btn) => {
      btn.hidden = isProjectMode() && !equity;
    });
    document.getElementById("gfLayerAnalysis")?.classList.toggle("hidden", isProjectMode() && !equity);
    renderKeyQueries(modelId);
    gf.updateLstScaleUI?.();
  }

  function getCities() {
    return gf.state.projectCityList;
  }

  function cityRunWarning(city) {
    return gf.adapter?.cityRunWarning(city) || null;
  }

  function updateMapWarning(city) {
    const { state, dom } = gf;
    if (!dom.mapWarningEl) return;
    const warning = isProjectMode() ? cityRunWarning(city) : null;
    if (warning) {
      dom.mapWarningEl.hidden = false;
      dom.mapWarningEl.textContent = warning;
    } else {
      dom.mapWarningEl.hidden = true;
      dom.mapWarningEl.textContent = "";
    }
  }

  function cityLstDisplay(city) {
    const { adapter } = gf;
    if (cityRunWarning(city)) return "⚠";
    const v = projectPrimaryMetric(city);
    return adapter?.formatPrimaryValueShort(v, activeProjectModelId(city)) ?? "—";
  }

  function barChartMax() {
    const { state } = gf;
    const vals = state.projectCityList
      .map((c) => projectPrimaryMetric(c))
      .filter((v) => v != null);
    return vals.length ? Math.max(...vals) : 1;
  }

  function updateModeChrome() {
    const { state } = gf;
    const cities = getCities();
    const { projectBadgeEl, cityCountBadgeEl } = gf.dom;
    if (projectBadgeEl) {
      projectBadgeEl.hidden = !isProjectMode();
      if (state.appMode === "published") projectBadgeEl.textContent = "Published";
      else projectBadgeEl.textContent = "Your project";
    }
    if (cityCountBadgeEl) {
      cityCountBadgeEl.textContent = `${cities.length} cit${cities.length === 1 ? "y" : "ies"}`;
    }
    const cityLabel = document.getElementById("gfCityListLabel");
    if (cityLabel) cityLabel.textContent = "Your cities";
    renderKeyQueries(state.projectModelId);
  }

  function resolveAppMode() {
    const { state } = gf;
    if (window.GF_PUBLISHED_MODE) {
      state.appMode = "published";
      return;
    }
    state.appMode = "project";
    state.projectId = localStorage.getItem("gf_project_id");
  }

  function syncProjectCityList() {
    const { state } = gf;
    const { adapter } = gf;
    if (!state.projectData?.cities) {
      state.projectCityList = [];
      return;
    }
    state.projectCityList = Object.entries(state.projectData.cities).map(([key, entry]) => ({
      key,
      name: entry.name || entry.address,
      color: entry.color || "#3d7ea6",
      month: entry.month ?? null,
      year: entry.year ?? null,
      model_id: entry.model_id || state.projectData.model_id || state.projectModelId,
      geocode: entry.geocode || null,
      temp: projectPrimaryMetric({
        ...entry,
        model_id: entry.model_id || state.projectData.model_id || state.projectModelId,
      }),
      run_stats: adapter?.cityRunStats(entry) || {},
      status: entry.status,
      address: entry.address,
      summary: entry.summary,
      vector_layer: entry.vector_layer,
      map_layers: entry.map_layers,
    }));
  }

  async function loadProject() {
    const { state } = gf;
    if (!state.projectId) return;
    const response = await fetch(`/api/projects/${state.projectId}`);
    if (!response.ok) throw new Error("Could not load project.");
    state.projectData = await response.json();
    state.projectModelId = state.projectData.model_id || "lst";
    if (state.projectId !== state.chatProjectId) {
      gf.resetChat?.(state.projectId);
    }
    state.projectLstRangeCache = null;
    state.projectGeojsonCache = {};
    await ensureAdapterModels();
    syncProjectCityList();
    applyDashboardShell(state.projectModelId);
    updateModeChrome();
  }

  function applyInternationalCityLayout(city) {
    const global = isGlobalCity(city);
    const center = document.querySelector(".gf-center");
    const validationSection = document.getElementById("gfValidationSection");
    const mapLayers = document.getElementById("gfMapLayersSection");

    center?.classList.toggle("gf-center-international", global);
    if (mapLayers) mapLayers.hidden = false;
    if (validationSection) validationSection.classList.remove("gf-validation-primary");

    ["density", "income", "ethnicity"].forEach((layerId) => {
      const toggle = document.querySelector(`[data-gf-layer="${layerId}"]`);
      if (toggle) toggle.hidden = global;
    });

    const tractsToggle = document.querySelector('[data-gf-layer="tracts"] span');
    if (tractsToggle) tractsToggle.textContent = global ? "Map zones" : "Census tracts";

    ["gfStatCounty", "gfStatPopulation", "gfStatIncome", "gfStatDensity"].forEach((id) => {
      const card = document.getElementById(id)?.closest(".gf-stat-card");
      if (card) card.hidden = global;
    });

    const tractsStatLabel = document.querySelector("#gfStatTracts")?.closest(".gf-stat-card")?.querySelector(".gf-stat-label");
    if (tractsStatLabel) tractsStatLabel.textContent = global ? "Map zones" : "Census tracts";

    document.querySelectorAll(".gf-action-equity").forEach((btn) => {
      if (global) {
        btn.hidden = true;
      } else {
        const equity = isEquityDashboard(gf.state.projectModelId);
        btn.hidden = isProjectMode() && !equity;
      }
    });

    renderKeyQueries(gf.state.projectModelId);
  }

  function refreshProjectUI() {
    gf.buildCityList?.();
    gf.buildBarChart?.();
    gf.buildCityGrid?.();
    applyInternationalCityLayout(getCities()[gf.state.activeCityIndex]);
  }

  Object.assign(gf, {
    isProjectMode,
    ensureAdapterModels,
    activeProjectModelId,
    modelPresentation,
    isEquityDashboard,
    keyQueriesForState,
    renderKeyQueries,
    projectPrimaryMetric,
    applyDashboardShell,
    getCities,
    cityRunWarning,
    updateMapWarning,
    cityLstDisplay,
    barChartMax,
    updateModeChrome,
    resolveAppMode,
    syncProjectCityList,
    loadProject,
    isGlobalCity,
    applyInternationalCityLayout,
    refreshProjectUI,
  });
})();
