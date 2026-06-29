/**
 * Urban Heat & Equity GUI Frame — chat context, queries, and report export.
 */
(function () {
  const gf = window.GfFrame;

  function activeCityKey() {
    const city = gf.getCities()[gf.state.activeCityIndex];
    return city?.key || null;
  }

  function chatContext() {
    const { state, adapter } = gf;
    const city = gf.getCities()[state.activeCityIndex];
    const modelId = gf.activeProjectModelId(city);
    const pres = gf.modelPresentation(modelId);
    const summary = state.cityLayersData?.summary || {};

    const runStats = adapter?.cityRunStats(city) || {};
    const validation = runStats.validation;
    const statsForChat = { ...runStats };
    delete statsForChat.validation;

    const ctx = {
      model: "equity",
      analysis_model: modelId,
      project_id: state.projectId,
      tract_layer_token:
        city?.status === "ready" && city?.key ? `${state.projectId}:${city.key}` : null,
      summary:
        adapter?.getPlugin(modelId)?.chatContextSummary(city) ||
        (pres.chatContextSummary
          ? pres.chatContextSummary.replace("{city}", city?.name || "this city")
          : state.cityLayersData
            ? `Census tract data for ${city?.name || "this city"} (${summary.county || ""}, ${summary.state || ""}).`
            : `Multi-city ${pres.chatAnalysisLabel || "analysis"} project.`),
      stats: {
        active_city: city?.name,
        observation_month: city?.month ?? null,
        observation_year: city?.year ?? null,
        ...summary,
      },
      logs: state.cityLayersData ? JSON.stringify(state.cityLayersData.sources || {}) : "",
      raster: runStats.geotiff || "",
    };

    Object.assign(ctx.stats, statsForChat);
    if (validation && !validation.skipped) {
      if (window.StaticChat?.formatValidationSummary) {
        ctx.validation_summary = window.StaticChat.formatValidationSummary(validation);
      }
      if (window.StaticChat?.validationForChat) {
        ctx.validation = window.StaticChat.validationForChat(validation);
      }
    }
    const warning = gf.cityRunWarning(city);
    if (warning) ctx.stats.tract_zonal_warning = warning;
    ctx.project_cities = state.projectCityList
      .filter((entry) => entry.status === "ready")
      .map((entry) => ({
        key: entry.key,
        name: entry.name || entry.address,
        address: entry.address,
        month: entry.month ?? null,
        year: entry.year ?? null,
        run_stats: entry.run_stats || {},
        summary: entry.summary || {},
      }));

    if (state.chatSeed?.city_comparison) {
      ctx.city_comparison = state.chatSeed.city_comparison;
    }
    const citySeed = state.chatSeed?.cities?.[city?.key] || {};
    if (citySeed.equity_burden) ctx.equity_burden = citySeed.equity_burden;
    if (citySeed.layer_correlations) ctx.layer_correlations = citySeed.layer_correlations;
    if (citySeed.validation_summary && !ctx.validation_summary) {
      ctx.validation_summary = citySeed.validation_summary;
    }
    if (citySeed.validation && !ctx.validation) ctx.validation = citySeed.validation;

    return ctx;
  }

  function defaultChatMessages() {
    const intro =
      gf.state.appMode === "published"
        ? "Welcome! Ask about heat burden, layer patterns, validation, or city comparisons — answers use precomputed project data."
        : "Welcome! Select a city, hover tracts for details, or click a tract to zoom in.";
    return [{ role: "assistant", text: intro }];
  }

  function resetChat(projectId) {
    const { state, dom } = gf;
    state.chatMessages = defaultChatMessages();
    state.chatProjectId = projectId ?? null;
    if (dom.queryInputEl) dom.queryInputEl.value = "";
    renderChat();
  }

  function setChatLoading(loading) {
    const { state, dom } = gf;
    state.chatLoading = Boolean(loading);
    if (dom.sendBtnEl) {
      dom.sendBtnEl.disabled = state.chatLoading;
      dom.sendBtnEl.setAttribute("aria-busy", state.chatLoading ? "true" : "false");
      dom.sendBtnEl.textContent = state.chatLoading ? "…" : "➤";
    }
    if (dom.queryInputEl) dom.queryInputEl.disabled = state.chatLoading;
    renderChat();
  }

  function renderChat() {
    const { state, dom } = gf;
    if (!dom.chatPanelEl) return;
    dom.chatPanelEl.innerHTML = "";
    state.chatMessages.forEach((msg) => {
      const bubble = document.createElement("div");
      bubble.className = `gf-msg gf-msg-${msg.role}`;
      bubble.textContent = msg.text;
      dom.chatPanelEl.appendChild(bubble);
    });
    if (state.chatLoading) {
      const pending = document.createElement("div");
      pending.className = "gf-msg gf-msg-assistant gf-msg-loading";
      pending.setAttribute("aria-live", "polite");
      pending.textContent = "Thinking…";
      dom.chatPanelEl.appendChild(pending);
    }
    dom.chatPanelEl.scrollTop = dom.chatPanelEl.scrollHeight;
  }

  function switchPanelTab(tab) {
    ["chat", "charts", "layers"].forEach((name) => {
      const panel = document.getElementById(`gfPanel${name.charAt(0).toUpperCase() + name.slice(1)}`);
      const tabBtn = document.getElementById(`gfTab${name.charAt(0).toUpperCase() + name.slice(1)}`);
      if (panel) panel.hidden = name !== tab;
      if (tabBtn) tabBtn.classList.toggle("active", name === tab);
    });
  }

  function followupErrorText(response, payload) {
    if (response.status === 429) {
      return typeof payload.detail === "string"
        ? payload.detail
        : "Too many chat requests. Please wait before trying again.";
    }
    if (response.status === 413) {
      return typeof payload.detail === "string" ? payload.detail : "Upload is too large.";
    }
    if (typeof payload.detail === "string") return payload.detail;
    if (Array.isArray(payload.detail) && payload.detail.length) {
      const first = payload.detail[0];
      if (first?.msg) {
        const field = Array.isArray(first.loc) ? first.loc.slice(-1)[0] : "";
        return field ? `${field}: ${first.msg}` : first.msg;
      }
    }
    return null;
  }

  function staticAnswer(question) {
    const ctx = chatContext();
    if (window.StaticChat?.staticChatAnswer) {
      return window.StaticChat.staticChatAnswer(question, ctx, gf.state.chatSeed, activeCityKey());
    }
    return "Static answers are not available.";
  }

  async function askQuestion(question) {
    const { state, dom } = gf;
    const check = window.AppLimits?.validateChatQuestion(question);
    if (check && !check.ok) {
      state.chatMessages.push({ role: "assistant", text: check.message });
      renderChat();
      switchPanelTab("chat");
      return;
    }
    const q = check?.question || (question || "").trim();
    if (!q) return;

    state.chatMessages.push({ role: "user", text: q });
    renderChat();
    switchPanelTab("chat");
    setChatLoading(true);

    if (state.appMode === "published") {
      state.chatMessages.push({ role: "assistant", text: staticAnswer(q) });
      setChatLoading(false);
      return;
    }

    try {
      const response = await fetch("/api/followup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, context: chatContext() }),
      });
      const payload = await response.json().catch(() => ({}));
      if (response.ok) {
        state.chatMessages.push({
          role: "assistant",
          text: payload.answer || "No answer returned.",
        });
      } else {
        const errText = followupErrorText(response, payload);
        state.chatMessages.push({
          role: "assistant",
          text: errText || staticAnswer(q),
        });
      }
    } catch {
      state.chatMessages.push({
        role: "assistant",
        text: staticAnswer(q),
      });
    } finally {
      setChatLoading(false);
    }
  }

  function reportChatPairs(maxPairs) {
    const { state } = gf;
    const limit = maxPairs ?? 5;
    const pairs = [];
    for (let i = 0; i < state.chatMessages.length; i += 1) {
      if (state.chatMessages[i].role !== "user") continue;
      const answer = state.chatMessages[i + 1]?.role === "assistant" ? state.chatMessages[i + 1].text : "";
      pairs.push({ question: state.chatMessages[i].text, answer });
    }
    return pairs.slice(-limit);
  }

  function parseReportError(response, payload) {
    if (response?.status === 405) {
      return "Report export is not available on the running server. Stop python serve.py, start it again, then retry.";
    }
    if (typeof payload.detail === "string") return payload.detail;
    return "Could not generate report.";
  }

  async function exportReport() {
    const { state } = gf;
    if (!gf.isProjectMode() || !state.projectId || state.appMode === "published") {
      state.chatMessages.push({
        role: "assistant",
        text: "PDF reports are available for your own project runs. Upload and process cities on Step 1, then return here to export.",
      });
      renderChat();
      switchPanelTab("chat");
      return;
    }

    const city = gf.getCities()[state.activeCityIndex];
    if (!city?.key || city.status !== "ready") {
      state.chatMessages.push({
        role: "assistant",
        text: "Select a ready city with completed analysis before exporting a report.",
      });
      renderChat();
      switchPanelTab("chat");
      return;
    }

    const exportBtn = document.getElementById("gfExportBtn");
    const priorLabel = exportBtn?.textContent;
    if (exportBtn) {
      exportBtn.disabled = true;
      exportBtn.textContent = "Generating PDF…";
    }

    try {
      const response = await fetch(`/api/projects/${state.projectId}/report`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          city_key: city.key,
          chat: reportChatPairs(5),
          max_chat_pairs: 5,
        }),
      });

      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        state.chatMessages.push({
          role: "assistant",
          text: parseReportError(response, payload),
        });
        renderChat();
        switchPanelTab("chat");
        return;
      }

      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const match = disposition.match(/filename="?([^";]+)"?/i);
      const filename = match?.[1] || `${state.projectData?.name || "report"}.pdf`;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch {
      state.chatMessages.push({
        role: "assistant",
        text: "Network error while generating the report. Check that the server is running.",
      });
      renderChat();
      switchPanelTab("chat");
    } finally {
      if (exportBtn) {
        exportBtn.disabled = false;
        exportBtn.textContent = priorLabel || "Export PDF report";
      }
    }
  }

  async function saveProject() {
    const { state } = gf;
    if (state.appMode !== "project" || !state.projectId) {
      state.chatMessages.push({
        role: "assistant",
        text: "Save a project after you have at least one city with completed analysis.",
      });
      renderChat();
      switchPanelTab("chat");
      return;
    }

    const saveBtn = document.getElementById("gfSaveProjectBtn");
    const priorLabel = saveBtn?.textContent;
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving…";
    }

    try {
      const response = await fetch(`/api/projects/${state.projectId}/publish`, { method: "POST" });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : "Could not save project.";
        state.chatMessages.push({ role: "assistant", text: detail });
      } else {
        const link = payload.viewer_path || payload.gallery_path || "publish/index.html";
        state.chatMessages.push({
          role: "assistant",
          text: `Project saved to publish folder (${payload.city_count || 0} cities). Open ${link} locally or push to GitHub Pages to share.`,
        });
      }
      renderChat();
      switchPanelTab("chat");
    } catch {
      state.chatMessages.push({
        role: "assistant",
        text: "Network error while saving. Check that the server is running.",
      });
      renderChat();
      switchPanelTab("chat");
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = priorLabel || "Save project";
      }
    }
  }

  Object.assign(gf, {
    chatContext,
    defaultChatMessages,
    resetChat,
    renderChat,
    switchPanelTab,
    followupErrorText,
    askQuestion,
    exportReport,
    saveProject,
  });
})();
