/**
 * Urban Heat & Equity GUI Frame — UI builders, controls, and activation.
 */
(function () {
  const gf = window.GfFrame;
  const { ANALYSIS_LAYER_ID, CHOROPLETH_LAYER_IDS } = gf;

  function updateStats() {
    const { state } = gf;
    const summary = state.cityLayersData?.summary || {};
    const set = (id, text) => {
      const el = document.getElementById(id);
      if (el) el.textContent = text;
    };
    set("gfStatCounty", summary.county || "—");
    set("gfStatTracts", gf.formatNumber(summary.tract_count));
    set("gfStatPopulation", gf.formatNumber(summary.total_population));
    set("gfStatIncome", summary.median_income_usd ? `$${gf.formatNumber(summary.median_income_usd)}` : "—");
    set(
      "gfStatDensity",
      summary.avg_density_per_km2 != null ? `${gf.formatNumber(summary.avg_density_per_km2)}/km²` : "—"
    );
  }

  async function selectCity(index) {
    const { state } = gf;
    state.activeCityIndex = index;
    const cities = gf.getCities();
    const city = cities[index];
    if (!city) return;

    document.querySelectorAll(".gf-city-btn").forEach((btn, i) => {
      btn.classList.toggle("active", i === index);
    });
    document.querySelectorAll(".gf-mini-city").forEach((cell, i) => {
      cell.classList.toggle("active", i === index);
    });

    if (city.status === "ready" && city.key) {
      await gf.loadProjectCity(city.key);
    }
    gf.applyInternationalCityLayout?.(city);
    buildValidationPanel();
  }

  function buildCityList() {
    const { state, dom } = gf;
    if (!dom.cityListEl) return;
    dom.cityListEl.innerHTML = "";
    const cities = gf.getCities();
    if (cities.length === 0) {
      const hint =
        gf.modelPresentation(state.projectModelId).emptyProjectHint ||
        "No cities in this project. Use <strong>Back to Ask</strong> to upload input files.";
      dom.cityListEl.innerHTML = `<p class="muted gf-project-hint">${hint}</p>`;
      return;
    }
    cities.forEach((city, index) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "gf-city-btn" + (index === state.activeCityIndex ? " active" : "");
      const warning = gf.cityRunWarning(city);
      const statusKey = city.status ? (warning ? "warn" : city.status) : null;
      const status =
        statusKey
          ? `<span class="gf-city-status gf-city-status-${statusKey}">${warning ? "needs review" : city.status}</span>`
          : "";
      btn.innerHTML = `
        <span class="gf-city-btn-left">
          <span class="gf-city-dot" style="background:${city.color}"></span>
          ${gf.cityListLabel(city)}${status}
        </span>
        <span class="gf-temp-pill" style="background:${city.color}22;color:${city.color}">${gf.cityLstDisplay(city)}</span>
      `;
      btn.addEventListener("click", () => selectCity(index));
      dom.cityListEl.appendChild(btn);
    });
  }

  function buildBarChart() {
    const { state, dom, adapter } = gf;
    if (!dom.barChartEl) return;
    dom.barChartEl.innerHTML = "";
    const cities = gf.getCities();
    const maxVal = gf.barChartMax();
    const pres = gf.modelPresentation(state.projectModelId);
    const label = pres.barChartHeadingProject || pres.barChartLabelProject;
    cities.forEach((city) => {
      const val = gf.projectPrimaryMetric(city);
      const pct = val != null ? Math.round((val / maxVal) * 100) : 0;
      const valLabel =
        val != null ? adapter?.formatPrimaryValueShort(val, gf.activeProjectModelId(city)) : "—";
      const row = document.createElement("div");
      row.className = "gf-chart-row";
      row.innerHTML = `
        <span>${gf.cityShort(city.name)}</span>
        <div class="gf-bar-track"><div class="gf-bar-fill" style="width:${pct}%;background:${city.color}"></div></div>
        <span class="gf-bar-val">${valLabel}</span>
      `;
      dom.barChartEl.appendChild(row);
    });
    const heading = document.querySelector("#gfPanelCharts .gf-panel-heading");
    if (heading) heading.textContent = label;
  }

  function updateValidationNav(show) {
    const nav = document.getElementById("gfValidationNavSection");
    const jumpBtn = document.getElementById("gfValidationJumpBtn");
    if (nav) nav.hidden = !show;
    if (jumpBtn) jumpBtn.hidden = !show;
  }

  function jumpToValidation() {
    const center = document.querySelector(".gf-center");
    const section = document.getElementById("gfValidationSection");
    if (!center || !section || section.hidden) return;
    center.scrollTo({ top: section.offsetTop, behavior: "smooth" });
    section.classList.add("gf-validation-highlight");
    window.setTimeout(() => section.classList.remove("gf-validation-highlight"), 1600);
  }

  function buildValidationPanel() {
    const { state } = gf;
    const panel = document.getElementById("gfValidationPanel");
    const section = document.getElementById("gfValidationSection");
    if (!panel) return;

    const city = gf.getCities()[state.activeCityIndex];
    const validation = gf.adapter?.cityRunStats(city)?.validation;
    const global = gf.isGlobalCity?.(city);
    const hasValidation = validation && !validation.skipped;
    const showSection =
      state.projectModelId === "lst" &&
      city?.status === "ready" &&
      (global || hasValidation);

    if (section) section.hidden = !showSection;
    updateValidationNav(hasValidation);
    gf.applyInternationalCityLayout?.(city);

    if (!showSection) {
      panel.innerHTML =
        '<p class="muted gf-validation-empty">Add reference temperatures on the Ask page when registering an LST city. Validation charts appear here after the run completes.</p>';
      return;
    }

    const cityKey = city.key;
    const base =
      state.appMode === "published"
        ? `./cities/${cityKey}/validation`
        : `/api/projects/${state.projectId}/cities/${cityKey}/validation`;
    const metrics = [
      ["Your reference mean", `${validation.reference_mean_C}°C`, "Average of your air-temperature readings"],
      ["Satellite LST mean", `${validation.lst_mean_C}°C`, "Mean land-surface temperature across the scene"],
      ["Bias", `${validation.bias_C}°C`, "Satellite LST minus your reference (positive = satellite warmer)"],
      ["RMSE", `${validation.rmse_C}°C`, "Typical error magnitude across all pixels"],
      ["MAE", `${validation.mae_C != null ? `${validation.mae_C}°C` : "—"}`, "Average absolute difference"],
      ["Readings", String(validation.n_reference_readings || 0), "Number of reference temperatures you provided"],
    ];
    const metricHtml = metrics
      .map(
        ([label, val, hint]) =>
          `<div class="gf-validation-metric" title="${hint}"><span>${label}</span><strong>${val}</strong></div>`
      )
      .join("");

    const charts = [];
    if (validation.boxplot_url) {
      charts.push(
        `<figure class="gf-validation-figure">
          <div class="gf-validation-figure-label">Offset distribution</div>
          <p class="gf-validation-explainer">Every satellite pixel is compared to your reference mean. The box shows the spread; the dashed green line is a perfect match (zero offset). Values above zero mean the satellite surface is warmer than your air reading — expected on sunny days.</p>
          <img src="${base}/${validation.boxplot_url}?v=${Date.now()}" alt="LST validation boxplot" />
          <figcaption>Summary table below the chart lists full-scene statistics across all ${gf.formatNumber(validation.n_pixels || 0)} pixels.</figcaption>
        </figure>`
      );
    }
    if (validation.regression_url && validation.regression) {
      const reg = validation.regression;
      const isQuantile =
        reg.method === "quantile_matched" || validation.regression_method === "quantile_matched";
      const explainer = isQuantile
        ? "Without GPS coordinates, each of your readings is paired with a matching percentile of the satellite temperature distribution. A strong slope with points above the green 1:1 line confirms the satellite runs warmer than air, as expected for LST."
        : "Each point is one of your reference stations plotted against the satellite pixel at that latitude/longitude. The orange line is the best linear fit; the green dashed line is a perfect 1:1 match.";
      const biasVal = reg.bias_C != null ? reg.bias_C : validation.bias_C;
      const caption = isQuantile
        ? `Distribution match — R² ${reg.r2}, RMSE ${reg.rmse_C}°C, bias ${biasVal >= 0 ? "+" : ""}${biasVal}°C. Add latitude/longitude to your CSV for station-level regression.`
        : `Station regression — R² ${reg.r2}, RMSE ${reg.rmse_C}°C at ${reg.n_points} locations.`;
      charts.push(
        `<figure class="gf-validation-figure">
          <div class="gf-validation-figure-label">Regression</div>
          <p class="gf-validation-explainer">${explainer}</p>
          <img src="${base}/${validation.regression_url}?v=${Date.now()}" alt="LST validation regression" />
          <figcaption>${caption}</figcaption>
        </figure>`
      );
    }

    let html = `
      <header class="gf-validation-header">
        <div>
          <span class="gf-validation-kicker">Ground truth check</span>
          <p class="gf-validation-lede">${city.name || "This city"}</p>
          <p class="gf-validation-sublede muted">Air temperature reference — satellite LST is usually warmer, so a positive bias is expected.</p>
        </div>
      </header>
      <div class="gf-validation-metrics">${metricHtml}</div>`;

    if (charts.length) {
      html += `<div class="gf-validation-charts">${charts.join("")}</div>`;
    } else {
      html += `<p class="muted gf-validation-empty">Charts are being generated. Re-run the city if this persists.</p>`;
    }

    if (validation.note) {
      html += `<div class="gf-validation-hint"><strong>How to read this</strong><ul class="gf-validation-hint-list">
        <li><strong>Air vs surface:</strong> You provided air-temperature references; the satellite measures land-surface temperature (LST). Surfaces heat up more than air in sunlight, so a +6–8°C bias is normal.</li>
        <li><strong>Boxplot:</strong> Shows how much each pixel differs from your reference mean. The median line near +6°C means typical pixels are about 6°C warmer than your readings.</li>
        <li><strong>Regression:</strong> Compares your readings to satellite values. Points above the green 1:1 line mean the satellite reads warmer than your reference.</li>
        <li><strong>Station CSV:</strong> Add <code>latitude</code> and <code>longitude</code> columns for point-by-point station validation instead of distribution matching.</li>
      </ul></div>`;
    }

    panel.innerHTML = html;
  }

  function buildCityGrid() {
    const { state, dom } = gf;
    if (!dom.cityGridEl) return;
    dom.cityGridEl.innerHTML = "";
    gf.getCities().forEach((city, index) => {
      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = "gf-mini-city" + (index === state.activeCityIndex ? " active" : "");
      const temp = gf.projectPrimaryMetric(city);
      const unit = gf.modelPresentation(gf.activeProjectModelId(city)).metricUnit || "";
      cell.innerHTML = `
        <div class="gf-mini-city-name">${gf.cityListLabel(city)}</div>
        <div class="gf-mini-city-temp" style="color:${city.color}">${temp != null ? `${temp}${unit}` : "—"}</div>
        <div class="gf-mini-city-state muted">${city.name.split(", ")[1] || ""}</div>
      `;
      cell.addEventListener("click", () => selectCity(index));
      dom.cityGridEl.appendChild(cell);
    });
  }

  function wirePanelResize() {
    const panel = document.getElementById("gfRightPanel");
    const handle = document.getElementById("gfPanelResizeHandle");
    if (!panel || !handle || handle.dataset.gfResizeWired === "1") return;
    handle.dataset.gfResizeWired = "1";

    const PANEL_WIDTH_KEY = "gf_panel_width";
    const PANEL_MIN = 250;
    const PANEL_MAX = 560;

    function clampWidth(value) {
      const max = Math.min(PANEL_MAX, Math.floor(window.innerWidth * 0.55));
      return Math.min(max, Math.max(PANEL_MIN, value));
    }

    function applyPanelWidth(px) {
      const width = clampWidth(px);
      panel.style.width = `${width}px`;
      document.documentElement.style.setProperty("--gf-panel-width", `${width}px`);
      localStorage.setItem(PANEL_WIDTH_KEY, String(width));
      if (document.getElementById("page-gfframe")?.classList.contains("active")) {
        gf.refreshMapSize();
      }
    }

    const saved = Number.parseInt(localStorage.getItem(PANEL_WIDTH_KEY) || "", 10);
    if (!Number.isNaN(saved)) applyPanelWidth(saved);

    let dragging = false;
    let startX = 0;
    let startWidth = 0;

    function stopDrag(event) {
      if (!dragging) return;
      dragging = false;
      handle.classList.remove("is-dragging");
      document.body.classList.remove("gf-panel-resizing");
      if (event?.pointerId != null && handle.releasePointerCapture) {
        try {
          handle.releasePointerCapture(event.pointerId);
        } catch {
          /* pointer already released */
        }
      }
    }

    handle.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      dragging = true;
      startX = event.clientX;
      startWidth = panel.getBoundingClientRect().width;
      handle.classList.add("is-dragging");
      document.body.classList.add("gf-panel-resizing");
      handle.setPointerCapture(event.pointerId);
      event.preventDefault();
    });

    handle.addEventListener("pointermove", (event) => {
      if (!dragging) return;
      applyPanelWidth(startWidth + (startX - event.clientX));
    });

    handle.addEventListener("pointerup", stopDrag);
    handle.addEventListener("pointercancel", stopDrag);

    handle.addEventListener("dblclick", () => {
      applyPanelWidth(PANEL_MIN);
    });
  }

  function wireControls() {
    const { dom, state } = gf;
    if (dom.keyQueriesEl) {
      dom.keyQueriesEl.addEventListener("click", (event) => {
        const btn = event.target.closest("button[data-gf-prompt]");
        if (!btn) return;
        gf.askQuestion(btn.dataset.gfPrompt || "");
      });
    }

    document.querySelectorAll(".gf-panel-tab").forEach((tab) => {
      tab.addEventListener("click", () => gf.switchPanelTab(tab.dataset.gfTab || "chat"));
    });

    document.querySelectorAll(".gf-layer-toggle").forEach((row) => {
      const toggle = row.querySelector(".gf-toggle");
      const layerId = row.dataset.gfLayer;
      if (!toggle || !CHOROPLETH_LAYER_IDS.includes(layerId)) return;
      toggle.addEventListener("click", () => {
        const enabling = !toggle.classList.contains("on");
        if (enabling) {
          CHOROPLETH_LAYER_IDS.forEach((id) => gf.setChoroplethLayerEnabled(id, id === layerId));
        } else {
          gf.setChoroplethLayerEnabled(layerId, false);
          if (!gf.anyChoroplethLayerEnabled()) {
            gf.setChoroplethLayerEnabled(ANALYSIS_LAYER_ID, true);
          }
        }
        gf.updateLstScaleUI();
        gf.renderActiveMapLayer();
      });
    });

    if (dom.lstScaleWrapEl) {
      dom.lstScaleWrapEl.addEventListener("click", (event) => {
        const btn = event.target.closest("[data-gf-lst-scale]");
        if (!btn) return;
        event.preventDefault();
        const mode = btn.getAttribute("data-gf-lst-scale") || "local";
        gf.setLstScaleMode(mode);
      });
    }

    if (dom.sendBtnEl) {
      dom.sendBtnEl.addEventListener("click", () => {
        gf.askQuestion(dom.queryInputEl?.value || "");
        if (dom.queryInputEl) dom.queryInputEl.value = "";
      });
    }

    if (dom.queryInputEl) {
      dom.queryInputEl.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          gf.askQuestion(dom.queryInputEl.value);
          dom.queryInputEl.value = "";
        }
      });
    }

    document.getElementById("gfExportBtn")?.addEventListener("click", () => {
      gf.exportReport();
    });

    document.getElementById("gfSaveProjectBtn")?.addEventListener("click", () => {
      gf.saveProject();
    });

    document.getElementById("gfZoomIn")?.addEventListener("click", () => state.map?.zoomIn({ duration: 200 }));
    document.getElementById("gfZoomOut")?.addEventListener("click", () => state.map?.zoomOut({ duration: 200 }));
    document.getElementById("gfZoomReset")?.addEventListener("click", () => {
      gf.fitMapBounds(state.cityLayersData?.vector_layer?.bounds_wgs84);
    });
    document.getElementById("gfAllCitiesBtn")?.addEventListener("click", () => gf.switchPanelTab("layers"));
    document.getElementById("gfJumpValidationBtn")?.addEventListener("click", jumpToValidation);
    document.getElementById("gfValidationJumpBtn")?.addEventListener("click", jumpToValidation);

    window.addEventListener("resize", () => {
      if (document.getElementById("page-gfframe")?.classList.contains("active")) {
        gf.refreshMapSize();
      }
    });

    wirePanelResize();
  }

  function activate() {
    const { state } = gf;
    gf.resolveAppMode();

    if (
      state.appMode === "project" &&
      (!state.projectId || !window.AppShell?.hasReadyProject?.())
    ) {
      window.AppShell?.showPage("ask");
      return;
    }

    gf.updateModeChrome();
    state.dataLoaded = false;
    state.tractGeojsonCache = { token: null, data: null };
    state.cityLayersData = null;
    state.activeCityIndex = 0;

    gf.renderChat();
    if (!state.uiWired) {
      wireControls();
      state.uiWired = true;
    }

    gf.afterLayout(async () => {
      await gf.ensureAdapterModels();
      await (window.AppLimits?.load?.() || Promise.resolve());
      window.AppLimits?.applyChatInputLimits?.(gf.dom.queryInputEl);

      if (state.appMode === "project") {
        try {
          await gf.loadProject();
        } catch {
          window.AppShell?.showPage("ask");
          return;
        }
      }

      gf.refreshProjectUI();
      buildValidationPanel();

      if (!state.dataLoaded) {
        state.dataLoaded = true;
        const cities = gf.getCities();
        if (cities.length) await selectCity(state.activeCityIndex);
        return;
      }
      gf.refreshMapSize();
      await gf.renderActiveMapLayer();
    });
  }

  Object.assign(gf, {
    updateStats,
    selectCity,
    buildCityList,
    buildBarChart,
    buildCityGrid,
    buildValidationPanel,
    jumpToValidation,
    updateValidationNav,
    wirePanelResize,
    wireControls,
    activate,
  });

  gf.init = activate;
  window.GfFrame = gf;
})();
