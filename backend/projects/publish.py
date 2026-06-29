"""Export a ready project as a static bundle for GitHub Pages."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.chat.equity_burden import analyze_equity_burden, analyze_project_equity_burden
from backend.chat.layer_correlation import analyze_layer_correlations
from backend.chat.validation_format import format_validation_summary, validation_for_llm
from backend.core.json_util import to_json_safe
from backend.projects.compare import compare_cities
from backend.projects.service import get_city_geojson, get_city_gpkg_path, get_project
from models.registry import resolve_model_id

ASSET_FILES = (
    "app.css",
    "limits.js",
    "dashboard_adapter.js",
    "model_plugin.js",
    "gf_frame_shared.js",
    "gf_frame_map.js",
    "gf_frame_chat.js",
    "gf_frame.js",
    "static_chat.js",
    "publish_bootstrap.js",
)

ASSET_DIRS = (
    "plugins",
    "vendor/maplibre-gl",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify(name: str) -> str:
    slug = re.sub(r"[^\w]+", "-", name.strip().lower()).strip("-")
    return slug[:80] or uuid.uuid4().hex[:8]


def _unique_slug(base: str, publish_dir: Path) -> str:
    slug = base
    counter = 2
    while (publish_dir / "projects" / slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


def _resolve_publish_slug(base: str, publish_dir: Path) -> str:
    """Reuse an existing folder for the same slug so re-save updates in place."""
    if (publish_dir / "projects" / base).is_dir():
        return base
    return _unique_slug(base, publish_dir)


def rebuild_projects_catalog(publish_dir: Path) -> list[dict[str, Any]]:
    """Build publish/projects.json from saved project manifests on disk."""
    projects_root = publish_dir / "projects"
    catalog: list[dict[str, Any]] = []
    if not projects_root.is_dir():
        return catalog

    for project_dir in sorted(projects_root.iterdir()):
        if not project_dir.is_dir():
            continue
        manifest_path = project_dir / "manifest.json"
        if not manifest_path.exists():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        slug = manifest.get("slug") or project_dir.name
        catalog.append(
            {
                "slug": slug,
                "name": manifest.get("name") or slug,
                "model_id": manifest.get("model_id"),
                "ready_count": manifest.get("ready_count") or len(manifest.get("cities") or {}),
                "published_at": manifest.get("published_at"),
                "viewer_url": f"projects/{slug}/index.html",
            }
        )

    catalog.sort(key=lambda entry: entry.get("published_at") or "", reverse=True)
    publish_dir.mkdir(parents=True, exist_ok=True)
    (publish_dir / "projects.json").write_text(
        json.dumps(catalog, indent=2),
        encoding="utf-8",
    )
    return catalog


def _ensure_publish_assets(web_dir: Path, publish_dir: Path) -> None:
    assets_dir = publish_dir / "_assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    for name in ASSET_FILES:
        src = web_dir / name
        dst = assets_dir / name
        if src.exists():
            shutil.copy2(src, dst)

    for rel in ASSET_DIRS:
        src_dir = web_dir / rel
        dst_dir = assets_dir / rel
        if src_dir.is_dir():
            if dst_dir.exists():
                shutil.rmtree(dst_dir)
            shutil.copytree(src_dir, dst_dir)


def _viewer_html(project_name: str, slug: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{project_name} — Geospatial Dashboard</title>
    <link rel="stylesheet" href="../../_assets/app.css?v=1" />
    <link rel="stylesheet" href="../../_assets/vendor/maplibre-gl/maplibre-gl.css" />
    <script>
      window.GF_PUBLISHED_MODE = true;
      window.GF_PUBLISH_ROOT = ".";
      window.GF_ASSETS_BASE = "../../_assets";
    </script>
  </head>
  <body class="gf-published-body">
    <div class="gf-published-shell">
      <section id="page-gfframe" class="page page-gfframe active">
        <div class="gf-app">
          <header class="gf-topbar">
            <div class="gf-topbar-icon" aria-hidden="true">🌡</div>
            <div>
              <div class="gf-topbar-title" id="gfTopbarTitle">{project_name}</div>
              <div class="gf-topbar-subtitle muted" id="gfTopbarSubtitle">Published project</div>
            </div>
            <span class="gf-badge gf-badge-project" id="gfProjectBadge">Published</span>
            <span class="gf-badge" id="gfCityCountBadge">0 cities</span>
            <a class="gf-export-btn" href="../../index.html">All projects</a>
          </header>
          <div class="gf-main">
            <aside class="gf-sidebar">
              <div class="gf-sidebar-section">
                <div class="gf-sidebar-label" id="gfCityListLabel">Your cities</div>
                <div id="gfCityList"></div>
              </div>
              <div class="gf-sidebar-section" id="gfKeyQueries">
                <div class="gf-sidebar-label">Key queries</div>
              </div>
              <div class="gf-sidebar-section" id="gfValidationNavSection" hidden>
                <button type="button" class="gf-action-btn gf-action-validation" id="gfJumpValidationBtn">
                  View LST validation ↓
                </button>
              </div>
              <div class="gf-sidebar-section gf-sidebar-section-last" id="gfMapLayersSection">
                <div class="gf-sidebar-label">Map layers</div>
                <div class="gf-layer-toggle" data-gf-layer="analysis" id="gfLayerAnalysis"><span id="gfLayerAnalysisLabel">Analysis heatmap</span><div class="gf-toggle on" role="switch" aria-checked="true"></div></div>
                <div class="gf-layer-toggle" data-gf-layer="tracts"><span>Census tracts</span><div class="gf-toggle on" role="switch" aria-checked="true"></div></div>
                <div class="gf-layer-toggle" data-gf-layer="density"><span>Population density</span><div class="gf-toggle" role="switch" aria-checked="false"></div></div>
                <div class="gf-layer-toggle" data-gf-layer="income"><span>Income overlay</span><div class="gf-toggle" role="switch" aria-checked="false"></div></div>
                <div class="gf-layer-toggle" data-gf-layer="ethnicity"><span>Ethnicity overlay</span><div class="gf-toggle" role="switch" aria-checked="false"></div></div>
              </div>
            </aside>
            <div class="gf-center">
              <div class="gf-center-viewport">
              <div class="gf-map-area" id="gfMapArea">
                <div class="gf-map-warning" id="gfMapWarning" hidden role="alert"></div>
                <div class="gf-map-viewport" id="gfMapViewport">
                  <div id="gfMapLibre" class="gf-map-libre hidden" aria-label="Interactive census tract map"></div>
                  <p class="gf-map-empty" id="gfMapEmpty">Select a city to load map layers…</p>
                </div>
                <p class="gf-map-loading" id="gfMapLoading" hidden>Loading city data…</p>
                <div class="gf-map-overlay-label" id="gfMapOverlay"></div>
                <div class="gf-legend">
                  <div class="gf-legend-bar">
                    <div class="gf-legend-cell" style="background:#3d7ea6"></div>
                    <div class="gf-legend-cell" style="background:#74add1"></div>
                    <div class="gf-legend-cell" style="background:#abd9e9"></div>
                    <div class="gf-legend-cell" style="background:#f3c89b"></div>
                    <div class="gf-legend-cell" style="background:#e07b32"></div>
                    <div class="gf-legend-cell" style="background:#c45a1a"></div>
                    <div class="gf-legend-cell" style="background:#9b2226"></div>
                  </div>
                  <div class="gf-legend-labels" id="gfLegendLabels"><span id="gfLegendLow">Low</span><span id="gfLegendTitle">Analysis</span><span id="gfLegendHigh">High</span></div>
                  <div class="gf-legend-scale" id="gfLstScaleWrap" hidden>
                    <button type="button" class="gf-scale-btn is-active" data-gf-lst-scale="local">This city</button>
                    <button type="button" class="gf-scale-btn" data-gf-lst-scale="project">Across cities</button>
                  </div>
                </div>
                <div class="gf-map-controls">
                  <button type="button" class="gf-map-ctrl-btn gf-validation-jump-btn" id="gfValidationJumpBtn" hidden title="Jump to validation charts">↓</button>
                  <button type="button" class="gf-map-ctrl-btn" id="gfZoomIn" title="Zoom in">+</button>
                  <button type="button" class="gf-map-ctrl-btn" id="gfZoomOut" title="Zoom out">−</button>
                  <button type="button" class="gf-map-ctrl-btn" id="gfZoomReset" title="Fit to view">Fit</button>
                  <button type="button" class="gf-map-ctrl-btn" id="gfAllCitiesBtn" title="All cities">◎</button>
                </div>
              </div>
              <div class="gf-stats-row">
                <div class="gf-stat-card"><div class="gf-stat-label">County</div><div class="gf-stat-val gf-stat-sm" id="gfStatCounty">—</div></div>
                <div class="gf-stat-card"><div class="gf-stat-label">Census tracts</div><div class="gf-stat-val" id="gfStatTracts">—</div></div>
                <div class="gf-stat-card"><div class="gf-stat-label">Population</div><div class="gf-stat-val gf-stat-sm" id="gfStatPopulation">—</div></div>
                <div class="gf-stat-card"><div class="gf-stat-label">Median income</div><div class="gf-stat-val gf-stat-sm" id="gfStatIncome">—</div></div>
                <div class="gf-stat-card"><div class="gf-stat-label">Avg. density</div><div class="gf-stat-val gf-stat-sm" id="gfStatDensity">—</div></div>
              </div>
              </div>
              <section class="gf-validation-section" id="gfValidationSection" hidden>
                <h3 class="gf-validation-heading">LST validation</h3>
                <div class="gf-validation-wrap" id="gfValidationPanel">
                  <p class="muted gf-validation-empty">Add reference temperatures when registering a city to see validation charts after LST runs.</p>
                </div>
              </section>
            </div>
            <aside class="gf-right-panel" id="gfRightPanel">
              <div class="gf-panel-resize-handle" id="gfPanelResizeHandle" role="separator" aria-orientation="vertical" aria-label="Drag to resize query panel" title="Drag to resize"></div>
              <div class="gf-panel-tab-row">
                <button type="button" class="gf-panel-tab active" id="gfTabChat" data-gf-tab="chat">Query</button>
                <button type="button" class="gf-panel-tab" id="gfTabCharts" data-gf-tab="charts">Charts</button>
                <button type="button" class="gf-panel-tab" id="gfTabLayers" data-gf-tab="layers">All cities</button>
              </div>
              <div class="gf-panel-content" id="gfPanelChat"></div>
              <div class="gf-panel-content" id="gfPanelCharts" hidden>
                <div class="gf-panel-heading">Primary metric by city</div>
                <div class="gf-chart-bar-wrap" id="gfBarChart"></div>
              </div>
              <div class="gf-panel-content" id="gfPanelLayers" hidden>
                <div class="gf-panel-heading">All cities — click to focus</div>
                <div class="gf-city-grid" id="gfCityGrid"></div>
              </div>
              <div class="gf-query-input-wrap">
                <label class="sr-only" for="gfQueryInput">Ask about the dashboard</label>
                <textarea class="gf-query-input" id="gfQueryInput" rows="2" placeholder="Ask a question about any city…"></textarea>
                <button type="button" class="gf-send-btn" id="gfSendBtn">➤</button>
              </div>
            </aside>
          </div>
        </div>
      </section>
    </div>
    <script type="module" src="../../_assets/dashboard_adapter.js?v=1"></script>
    <script src="../../_assets/limits.js?v=1" defer></script>
    <script src="../../_assets/gf_frame_shared.js?v=1" defer></script>
    <script src="../../_assets/gf_frame_map.js?v=1" defer></script>
    <script src="../../_assets/static_chat.js?v=1" defer></script>
    <script src="../../_assets/gf_frame_chat.js?v=1" defer></script>
    <script src="../../_assets/vendor/maplibre-gl/maplibre-gl.js" defer></script>
    <script src="../../_assets/gf_frame.js?v=1" defer></script>
    <script src="../../_assets/publish_bootstrap.js?v=1" defer></script>
  </body>
</html>
"""


def _build_chat_seed(
    project_id: str,
    project: dict,
    *,
    projects_dir: Path,
) -> dict[str, Any]:
    """Precompute chat enrichments for static fallback answers."""
    model_id = resolve_model_id(project.get("model_id"))
    seed: dict[str, Any] = {"model_id": model_id}

    try:
        seed["city_comparison"] = compare_cities(
            project_id,
            "Compare all cities in this project",
            projects_dir=projects_dir,
        )
    except Exception:
        seed["city_comparison"] = None

    if model_id != "obia":
        try:
            seed["project_equity_burden"] = analyze_project_equity_burden(
                project_id,
                "Which tracts have the highest heat-equity burden?",
                projects_dir=projects_dir,
            )
        except Exception:
            seed["project_equity_burden"] = None

    per_city: dict[str, Any] = {}
    for city_key, entry in (project.get("cities") or {}).items():
        if entry.get("status") != "ready":
            continue
        city_seed: dict[str, Any] = {}
        try:
            gpkg = get_city_gpkg_path(project_id, city_key, projects_dir=projects_dir)
            city_name = entry.get("name") or entry.get("address")
            if model_id != "obia":
                city_seed["equity_burden"] = analyze_equity_burden(
                    gpkg,
                    "Which tracts have the highest heat-equity burden?",
                    city_name=city_name,
                )
                city_seed["layer_correlations"] = analyze_layer_correlations(
                    gpkg, city_name=city_name
                )
        except Exception:
            pass
        run_stats = entry.get("run_stats") or entry.get("lst_stats") or {}
        validation = run_stats.get("validation")
        if isinstance(validation, dict) and not validation.get("skipped"):
            llm_val = validation_for_llm(validation)
            if llm_val:
                city_seed["validation"] = llm_val
            summary = format_validation_summary(validation)
            if summary:
                city_seed["validation_summary"] = summary
        per_city[city_key] = city_seed

    seed["cities"] = per_city
    return to_json_safe(seed)


def _copy_city_validation(
    project_id: str,
    city_key: str,
    city_dir: Path,
    *,
    projects_dir: Path,
) -> None:
    val_src = projects_dir / project_id / "cities" / city_key / "validation"
    if not val_src.is_dir():
        return
    val_dst = city_dir / "validation"
    val_dst.mkdir(parents=True, exist_ok=True)
    for name in ("validation_boxplot.png", "validation_regression.png", "validation.json"):
        src = val_src / name
        if src.is_file():
            shutil.copy2(src, val_dst / name)


def _scrub_city_for_publish(
    city_key: str,
    city: dict,
    *,
    slug: str,
) -> dict[str, Any]:
    out = dict(city)
    vector = dict(out.get("vector_layer") or {})
    if vector:
        vector["geojson_url"] = f"./cities/{city_key}/tracts.geojson"
        vector.pop("gpkg_url", None)
        out["vector_layer"] = vector
    out.pop("geojson_url", None)
    out.pop("gpkg_url", None)
    return out


def publish_project(
    project_id: str,
    *,
    projects_dir: Path,
    publish_dir: Path,
    web_dir: Path,
) -> dict[str, Any]:
    project = get_project(project_id, projects_dir=projects_dir)
    ready_count = project.get("ready_count") or 0
    if ready_count < 1:
        raise ValueError("Publish at least one city with completed analysis first.")

    _ensure_publish_assets(web_dir, publish_dir)

    base_slug = slugify(project.get("name") or project_id)
    slug = _resolve_publish_slug(base_slug, publish_dir)
    project_dir = publish_dir / "projects" / slug
    project_dir.mkdir(parents=True, exist_ok=True)

    cities_parent = project_dir / "cities"
    if cities_parent.exists():
        shutil.rmtree(cities_parent)

    cities_out: dict[str, Any] = {}
    for city_key, entry in (project.get("cities") or {}).items():
        if entry.get("status") != "ready":
            continue
        city_dir = project_dir / "cities" / city_key
        city_dir.mkdir(parents=True, exist_ok=True)

        geojson = get_city_geojson(project_id, city_key, projects_dir=projects_dir)
        (city_dir / "tracts.geojson").write_text(
            json.dumps(to_json_safe(geojson)),
            encoding="utf-8",
        )
        _copy_city_validation(project_id, city_key, city_dir, projects_dir=projects_dir)

        cities_out[city_key] = _scrub_city_for_publish(city_key, entry, slug=slug)

    manifest = {
        "id": project_id,
        "slug": slug,
        "name": project.get("name"),
        "model_id": project.get("model_id"),
        "published_at": _now_iso(),
        "ready_count": len(cities_out),
        "cities": cities_out,
    }
    (project_dir / "manifest.json").write_text(
        json.dumps(to_json_safe(manifest), indent=2),
        encoding="utf-8",
    )

    chat_seed = _build_chat_seed(project_id, project, projects_dir=projects_dir)
    (project_dir / "chat_seed.json").write_text(
        json.dumps(chat_seed, indent=2),
        encoding="utf-8",
    )

    (project_dir / "index.html").write_text(
        _viewer_html(project.get("name") or slug, slug),
        encoding="utf-8",
    )

    rebuild_projects_catalog(publish_dir)

    return {
        "slug": slug,
        "name": project.get("name"),
        "viewer_path": f"/publish/projects/{slug}/index.html",
        "gallery_path": "/publish/index.html",
        "city_count": len(cities_out),
        "published_at": manifest["published_at"],
    }
