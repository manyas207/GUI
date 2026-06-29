/**
 * Client-side chat answers for published (static) projects — no backend LLM.
 */
(function () {
  const EQUITY_KEYWORDS = [
    "burden",
    "burdened",
    "vulnerability",
    "vulnerable",
    "equity",
    "low-income",
    "low income",
    "socioeconomic",
    "disadvantaged",
    "environmental justice",
    "inequity",
    "inequitable",
  ];
  const HEAT_KEYWORDS = ["heat", "lst", "temperature", "thermal", "hot", "warm"];
  const CORRELATION_KEYWORDS = [
    "correlat",
    "relationship",
    "association",
    "pattern",
    "versus",
    " vs ",
    "trend",
    "related to",
    "link between",
  ];
  const COMPARE_KEYWORDS = [
    "compare",
    "comparison",
    "which city",
    "across cities",
    "between cities",
    "all cities",
    "highest city",
    "hottest city",
    "warmest city",
    "coolest city",
    "coldest city",
  ];
  const HEAT_ONLY_KEYWORDS = [
    "hottest",
    "warmest",
    "highest lst",
    "highest temperature",
    "coldest",
    "coolest",
    "lowest lst",
    "lowest temperature",
    "where is it hot",
  ];
  const HELP_KEYWORDS = ["help", "what can", "how do i", "what questions", "what should i ask"];
  const OBIA_KEYWORDS = ["land cover", "land-cover", "obia", "segment", "urban", "vegetation", "classification"];

  function isEquityBurdenQuestion(question) {
    const q = question.toLowerCase();
    if (EQUITY_KEYWORDS.some((kw) => q.includes(kw))) return true;
    const hasHeat = HEAT_KEYWORDS.some((kw) => q.includes(kw));
    const hasVuln = [
      "low",
      "income",
      "poverty",
      "poor",
      "minority",
      "hispanic",
      "black",
      "latino",
      "disadvantaged",
      "overlap",
    ].some((w) => q.includes(w));
    return hasHeat && hasVuln;
  }

  function isCorrelationQuestion(question) {
    const q = question.toLowerCase();
    if (CORRELATION_KEYWORDS.some((kw) => q.includes(kw))) return true;
    return q.includes("compare") && (q.includes("layer") || q.includes("income") || q.includes("density"));
  }

  function isCompareQuestion(question) {
    const q = question.toLowerCase();
    return COMPARE_KEYWORDS.some((kw) => q.includes(kw));
  }

  function isHeatOnlyQuestion(question) {
    const q = question.toLowerCase();
    if (isEquityBurdenQuestion(question)) return false;
    return HEAT_ONLY_KEYWORDS.some((kw) => q.includes(kw)) || (HEAT_KEYWORDS.some((kw) => q.includes(kw)) && q.includes("tract"));
  }

  function isValidationQuestion(question) {
    const q = question.toLowerCase();
    return [
      "validation",
      "ground truth",
      "ground-truth",
      "reference temp",
      "reference reading",
      "boxplot",
      "regression",
      "rmse",
      "bias",
      "accuracy",
    ].some((kw) => q.includes(kw));
  }

  function isHelpQuestion(question) {
    const q = question.toLowerCase().trim();
    return HELP_KEYWORDS.some((kw) => q.includes(kw)) || q === "?";
  }

  function isObiaQuestion(question) {
    return (question || "").toLowerCase().includes("obia") || OBIA_KEYWORDS.some((kw) => question.toLowerCase().includes(kw));
  }

  function formatValidationSummary(validation) {
    if (!validation || validation.skipped) return null;
    const lines = [
      "LST validation (your reference readings vs satellite LST):",
      `- Reference mean: ${validation.reference_mean_C}°C (${validation.n_reference_readings || 0} readings)`,
      `- Satellite LST mean: ${validation.lst_mean_C}°C`,
      `- Bias (LST − reference): ${validation.bias_C}°C`,
      `- RMSE: ${validation.rmse_C}°C`,
    ];
    if (validation.mae_C != null) lines.push(`- MAE: ${validation.mae_C}°C`);
    const reg = validation.regression;
    if (reg) {
      if (reg.method === "quantile_matched" || validation.regression_method === "quantile_matched") {
        lines.push(
          `- Distribution comparison: R² ${reg.r2}, RMSE ${reg.rmse_C}°C (quantile-matched; add lat/lon in CSV for station regression)`
        );
      } else {
        lines.push(
          `- Station regression: R² ${reg.r2}, RMSE ${reg.rmse_C}°C (${reg.n_points || 0} geolocated points)`
        );
      }
    }
    lines.push(
      "- Interpretation: reference readings are air temperature; satellite values are land-surface temperature (LST). LST is typically several degrees warmer on sunny days, so a positive bias is expected—not a sign the retrieval failed."
    );
    lines.push("Scroll below the map (or use View validation in the sidebar) for charts.");
    return lines.join("\n");
  }

  function validationForChat(validation) {
    if (!validation || validation.skipped) return null;
    const slim = {
      reference_mean_C: validation.reference_mean_C,
      reference_temps_C: validation.reference_temps_C,
      lst_mean_C: validation.lst_mean_C,
      lst_median_C: validation.lst_median_C,
      bias_C: validation.bias_C,
      rmse_C: validation.rmse_C,
      mae_C: validation.mae_C,
      n_reference_readings: validation.n_reference_readings,
      n_pixels: validation.n_pixels,
      regression_method: validation.regression_method,
      interpretation:
        "Reference readings are air temperature; satellite values are land-surface temperature (LST). Positive bias is expected on sunny days.",
    };
    if (validation.regression) {
      const reg = validation.regression;
      slim.regression = {
        r2: reg.r2,
        rmse_C: reg.rmse_C,
        mae_C: reg.mae_C,
        bias_C: reg.bias_C,
        slope: reg.slope,
        intercept_C: reg.intercept_C,
        n_points: reg.n_points,
        method: reg.method,
      };
    }
    return slim;
  }

  function shortCity(name) {
    if (!name) return "This city";
    return String(name).split(",")[0].trim();
  }

  function shortTract(name, geoid) {
    if (name) return String(name).split(",")[0].trim();
    return geoid ? `Tract ${geoid}` : "Tract";
  }

  function fmtMoney(value) {
    if (value == null || Number.isNaN(Number(value))) return "—";
    return `$${Math.round(Number(value)).toLocaleString()}`;
  }

  function fmtPct(value) {
    if (value == null || Number.isNaN(Number(value))) return "—";
    return `${Number(value).toFixed(1)}%`;
  }

  function fmtTractBrief(tract) {
    const parts = [];
    if (tract.lst_mean_C != null) parts.push(`${tract.lst_mean_C}°C`);
    if (tract.median_income_usd != null) parts.push(fmtMoney(tract.median_income_usd));
    if (tract.hispanic_pct != null) parts.push(`${fmtPct(tract.hispanic_pct)} Hispanic`);
    if (tract.black_pct != null) parts.push(`${fmtPct(tract.black_pct)} Black`);
    if (tract.burden_score != null) parts.push(`burden ${Number(tract.burden_score).toFixed(2)}`);
    return parts.join(", ") || "see map";
  }

  function hotTractContrasts(equity) {
    const contrasts = [];
    if (equity?.cities?.length) {
      equity.cities.forEach((cityResult) => {
        const hot = cityResult.highest_lst_tract;
        const top = (cityResult.top_burdened_tracts || [])[0];
        if (hot && top && hot.GEOID !== top.GEOID) {
          contrasts.push({ hot, top, city: cityResult.city || cityResult.city_key });
        }
      });
      return contrasts;
    }
    const hot = equity?.highest_lst_tract;
    const top = (equity?.top_burdened_tracts || [])[0];
    if (hot && top && hot.GEOID !== top.GEOID) {
      contrasts.push({ hot, top, city: equity.city });
    }
    return contrasts;
  }

  function formatEquityBurdenAnswer(equity) {
    if (!equity) return null;
    let topTracts = equity.top_burdened_tracts || [];
    if (!topTracts.length && equity.cities) {
      const flat = [];
      (equity.cities || []).forEach((city) => {
        (city.top_burdened_tracts || []).forEach((t) =>
          flat.push({ ...t, city: city.city || city.city_key })
        );
      });
      flat.sort((a, b) => (b.burden_score || 0) - (a.burden_score || 0));
      if (flat.length) topTracts = flat;
    }
    if (!topTracts.length) return equity.summary || null;

    const lines = [];
    const cities = equity.cities || [];

    if (cities.length > 1) {
      lines.push(`HEAT-EQUITY BURDEN (${cities.length} cities)`);
      lines.push("");
      lines.push("Highest burden per city:");
      cities.forEach((cityResult) => {
        const top = (cityResult.top_burdened_tracts || [])[0];
        if (!top) return;
        const cityLabel = shortCity(cityResult.city);
        lines.push(`  ${cityLabel}: ${shortTract(top.acs_name, top.GEOID)}`);
        lines.push(`    ${fmtTractBrief(top)}`);
      });
      if (topTracts.length > cities.length) {
        lines.push("");
        lines.push("Project-wide ranking:");
        topTracts.slice(0, 5).forEach((tract, i) => {
          const cityBit = tract.city ? ` (${shortCity(tract.city)})` : "";
          lines.push(`  ${i + 1}. ${shortTract(tract.acs_name, tract.GEOID)}${cityBit} — ${fmtTractBrief(tract)}`);
        });
      }
    } else {
      const cityLabel = shortCity(equity.city || cities[0]?.city);
      const lead = topTracts[0];
      lines.push(`HEAT-EQUITY BURDEN — ${cityLabel}`);
      lines.push("");
      lines.push(`Most burdened: ${shortTract(lead.acs_name, lead.GEOID)}`);
      lines.push(`  ${fmtTractBrief(lead)}`);
      if (topTracts.length > 1) {
        lines.push("");
        lines.push("Also high burden:");
        topTracts.slice(1, 5).forEach((tract, i) => {
          lines.push(`  ${i + 2}. ${shortTract(tract.acs_name, tract.GEOID)} — ${fmtTractBrief(tract)}`);
        });
      }
    }

    if (equity.summary) {
      lines.push("");
      lines.push(equity.summary);
    }

    const contrasts = hotTractContrasts(equity);
    if (contrasts.length) {
      lines.push("");
      lines.push("Note — hottest is not the same as most burdened:");
      contrasts.slice(0, 3).forEach(({ hot, top, city }) => {
        const cityLabel = shortCity(city);
        lines.push(
          `  ${cityLabel}: ${shortTract(hot.acs_name, hot.GEOID)} is hottest (${hot.lst_mean_C}°C, ${fmtMoney(hot.median_income_usd)}), but ${shortTract(top.acs_name, top.GEOID)} has greater combined burden (${top.lst_mean_C}°C, ${fmtMoney(top.median_income_usd)}).`
        );
      });
    }

    return lines.join("\n").trim();
  }

  function formatHeatAnswer(equity, context) {
    const hot = equity?.highest_lst_tract;
    if (hot) {
      const cityLabel = shortCity(equity.city || context.stats?.active_city);
      return [
        `Hottest tract — ${cityLabel}`,
        "",
        `${shortTract(hot.acs_name, hot.GEOID)}: ${hot.lst_mean_C}°C`,
        `Median income: ${fmtMoney(hot.median_income_usd)}`,
        "",
        "Heat alone does not equal heat-equity burden. Ask about burden or vulnerability to see where high LST overlaps with lower income or higher density.",
      ].join("\n");
    }

    const stats = context.stats || {};
    if (stats.max_lst_C != null || stats.mean_C != null) {
      const cityLabel = shortCity(stats.active_city);
      const lines = [`Temperature summary — ${cityLabel}`];
      if (stats.mean_C != null) lines.push(`- City mean LST: ${stats.mean_C}°C`);
      if (stats.max_lst_C != null) lines.push(`- Highest tract LST: ${stats.max_lst_C}°C`);
      if (stats.min_lst_C != null) lines.push(`- Lowest tract LST: ${stats.min_lst_C}°C`);
      return lines.join("\n");
    }
    return null;
  }

  function formatCorrelationAnswer(data) {
    if (!data) return "";
    const correlations = data.correlations || [];
    if (!correlations.length) return data.summary || "Correlation data is not available for this city.";

    const paragraphs = [];
    if (data.narrative_lead) paragraphs.push(data.narrative_lead);
    else if (data.summary) paragraphs.push(data.summary);

    const strong = correlations.filter((c) => Math.abs(c.pearson_r) >= 0.25);
    if (strong.length) {
      const lead = strong[0];
      if (lead.interpretation && !paragraphs.some((p) => p.includes(lead.interpretation))) {
        paragraphs.push(lead.interpretation);
      }
      if (strong.length > 1) {
        const rest = strong
          .slice(1, 3)
          .map((c) => c.interpretation)
          .filter(Boolean)
          .join(" ");
        if (rest) paragraphs.push(rest);
      }
    }

    const city = shortCity(data.city);
    const tractCount = data.tract_count || 0;
    paragraphs.push(
      `These patterns are estimated across ${tractCount} tracts in ${city}. Correlation describes how variables move together—not what causes what.`
    );
    return paragraphs.filter(Boolean).join("\n\n").trim();
  }

  function formatComparisonAnswer(comparison) {
    if (!comparison) return null;
    const lines = [];
    if (comparison.summary) lines.push(comparison.summary);

    const highest = comparison.highest;
    const lowest = comparison.lowest;
    if (highest && lowest && highest.name !== lowest.name) {
      const metric = (comparison.metric || "value").replace(/_/g, " ");
      lines.push(
        `Highest ${metric}: ${highest.name} (${highest.value}). Lowest: ${lowest.name} (${lowest.value}).`
      );
    } else if (comparison.hottest) {
      lines.push(`Hottest city in this project: ${comparison.hottest.name} (${comparison.hottest.value}°C).`);
    }

    const cities = comparison.cities || [];
    if (cities.length > 1 && cities.length <= 6) {
      lines.push("");
      lines.push("By city:");
      cities.forEach((row) => {
        if (row.value == null) return;
        lines.push(`  ${row.name}: ${row.value}`);
      });
    }
    return lines.filter(Boolean).join("\n").trim() || null;
  }

  function formatCityOverview(context) {
    const stats = context.stats || {};
    const cityLabel = shortCity(stats.active_city);
    const model = (context.analysis_model || "").toLowerCase();
    const lines = [`${cityLabel} — dashboard summary`];

    if (model === "obia") {
      if (stats.labeled_segments != null) lines.push(`- Labeled segments: ${stats.labeled_segments}`);
      if (stats.total_segments != null) lines.push(`- Total segments: ${stats.total_segments}`);
      if (stats.tract_mean_mode_pct != null) {
        lines.push(`- Mean dominant-class share: ${stats.tract_mean_mode_pct}%`);
      }
      lines.push("");
      lines.push("Ask about land cover, segments, or compare cities in this project.");
      return lines.join("\n");
    }

    const bullets = [];
    if (stats.county) bullets.push(`County: ${stats.county}${stats.state ? `, ${stats.state}` : ""}`);
    if (stats.tract_count != null) bullets.push(`Census tracts: ${stats.tract_count}`);
    if (stats.total_population != null) bullets.push(`Population: ${Number(stats.total_population).toLocaleString()}`);
    if (stats.median_income_usd != null) bullets.push(`Median income: ${fmtMoney(stats.median_income_usd)}`);
    if (stats.mean_C != null) bullets.push(`Mean LST: ${stats.mean_C}°C`);
    if (stats.observation_month && stats.observation_year) {
      bullets.push(`Observation: ${stats.observation_month}/${stats.observation_year}`);
    }
    if (bullets.length) {
      lines.push("");
      bullets.forEach((b) => lines.push(`- ${b}`));
    }

    lines.push("");
    lines.push(
      "Try: “Which tracts have the highest heat-equity burden?”, “How does income relate to LST?”, or “Compare cities”."
    );
    if (context.validation_summary) {
      lines.push("");
      lines.push("This city includes ground-truth validation — ask about accuracy or bias.");
    }
    return lines.join("\n");
  }

  function formatHelpAnswer(context) {
    const model = (context.analysis_model || "").toLowerCase();
    if (model === "obia") {
      return [
        "You can ask about:",
        "- Land-cover patterns and segment counts",
        "- Comparisons across cities in this project",
        "",
        "Select a city first for city-specific answers.",
      ].join("\n");
    }
    return [
      "You can ask about:",
      "- Heat-equity burden (hot tracts with lower income or higher vulnerability)",
      "- Hottest tracts and temperature patterns",
      "- How LST relates to income, density, or ethnicity",
      "- Comparisons across cities in this project",
      "- LST validation (bias, RMSE, regression) if you uploaded reference readings",
      "",
      "Select a city first for city-specific answers.",
    ].join("\n");
  }

  function formatObiaAnswer(context) {
    const stats = context.stats || {};
    const cityLabel = shortCity(stats.active_city);
    const lines = [`OBIA land cover — ${cityLabel}`];
    if (stats.labeled_segments != null) lines.push(`- Labeled segments: ${stats.labeled_segments}`);
    if (stats.class_counts && typeof stats.class_counts === "object") {
      lines.push("- Class counts:");
      Object.entries(stats.class_counts).forEach(([cls, count]) => {
        lines.push(`  ${cls}: ${count}`);
      });
    }
    if (lines.length <= 1) {
      lines.push("- Run stats are in the map sidebar. Hover tracts for dominant land-cover class.");
    }
    return lines.join("\n");
  }

  function fallbackAnswer(question, context) {
    if (isHelpQuestion(question)) return formatHelpAnswer(context);

    const overview = formatCityOverview(context);
    if (overview && !question.match(/^\s*(hi|hello|hey)\s*[!?.]?\s*$/i)) {
      return `${overview}\n\nI could not match a specific answer for: “${question}”. Try one of the suggested questions above.`;
    }

    const model = (context.analysis_model || "").toLowerCase();
    const label = model === "obia" ? "OBIA land-cover dashboard" : "equity dashboard";
    return `Based on the ${label}, select a city and try asking about heat burden, correlations, validation, or city comparisons.\n\nQuestion: “${question}”`;
  }

  function enrichContext(question, context, chatSeed, activeCityKey) {
    const enriched = { ...context };
    if (!chatSeed) return enriched;

    if (!enriched.city_comparison && chatSeed.city_comparison) {
      enriched.city_comparison = chatSeed.city_comparison;
    }

    const citySeed = chatSeed.cities?.[activeCityKey] || {};
    const needsEquity =
      isEquityBurdenQuestion(question) || isHeatOnlyQuestion(question) || isHeatQuestionLoose(question);

    if (needsEquity) {
      enriched.equity_burden =
        citySeed.equity_burden || chatSeed.project_equity_burden || enriched.equity_burden;
    }
    if (isCorrelationQuestion(question)) {
      enriched.layer_correlations = citySeed.layer_correlations || enriched.layer_correlations;
    }
    if (!enriched.validation_summary && citySeed.validation_summary) {
      enriched.validation_summary = citySeed.validation_summary;
    }
    if (!enriched.validation && citySeed.validation) {
      enriched.validation = citySeed.validation;
    }
    return enriched;
  }

  function isHeatQuestionLoose(question) {
    const q = question.toLowerCase();
    return HEAT_KEYWORDS.some((kw) => q.includes(kw)) && !isCompareQuestion(question);
  }

  function staticChatAnswer(question, context, chatSeed, activeCityKey) {
    const enriched = enrichContext(question, context, chatSeed, activeCityKey);
    const q = (question || "").trim();
    if (!q) return formatHelpAnswer(enriched);

    if (isHelpQuestion(q)) return formatHelpAnswer(enriched);

    if (isValidationQuestion(q) && enriched.validation_summary) {
      return enriched.validation_summary;
    }

    if (isEquityBurdenQuestion(q)) {
      const equityAnswer = formatEquityBurdenAnswer(enriched.equity_burden);
      if (equityAnswer) return equityAnswer;
    }

    if (isHeatOnlyQuestion(q) || (isHeatQuestionLoose(q) && !isCorrelationQuestion(q))) {
      const heatAnswer = formatHeatAnswer(enriched.equity_burden, enriched);
      if (heatAnswer) return heatAnswer;
    }

    if (isCorrelationQuestion(q) && enriched.layer_correlations) {
      const corrAnswer = formatCorrelationAnswer(enriched.layer_correlations);
      if (corrAnswer) return corrAnswer;
    }

    if (isCompareQuestion(q) && enriched.city_comparison) {
      const compareAnswer = formatComparisonAnswer(enriched.city_comparison);
      if (compareAnswer) return compareAnswer;
    }

    if ((enriched.analysis_model || "").toLowerCase() === "obia" && isObiaQuestion(q)) {
      return formatObiaAnswer(enriched);
    }

    if (enriched.city_comparison?.summary && isCompareQuestion(q)) {
      return enriched.city_comparison.summary;
    }

    if (!isEquityBurdenQuestion(q) && !isCorrelationQuestion(q) && !isValidationQuestion(q)) {
      const overview = formatCityOverview(enriched);
      if (overview && q.length < 80) return overview;
    }

    return fallbackAnswer(q, enriched);
  }

  window.StaticChat = {
    staticChatAnswer,
    isEquityBurdenQuestion,
    isCorrelationQuestion,
    isValidationQuestion,
    formatValidationSummary,
    validationForChat,
  };
})();
