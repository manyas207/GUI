"""ModelSpec wiring for direct-map unsupervised K-Means classification.

This version displays cluster polygons directly, not census tract summaries.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd

from backend.core.constants import RASTER_SUFFIXES, TRACT_LAYER
from backend.layers.orchestrator import load_city_layers
from models.contract import (
    InputField,
    ModelResult,
    ModelSpec,
    PostProcessResult,
    RunContext,
)
from models.unsupervised_core import compute_unsupervised

UNSUPERVISED_VECTOR_FIELDS = (
    "cluster_id",
    "cluster_label",
    "cluster_area",
)


def _pick_raster(paths: list[Path]) -> Path:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]
    if not rasters:
        raise ValueError("Upload one stacked multispectral GeoTIFF for this model.")
    return max(rasters, key=lambda p: p.stat().st_size)


def _run_unsupervised(paths: list[Path], ctx: RunContext) -> ModelResult:
    raster = _pick_raster(paths)
    out_dir = ctx.city_dir / "unsupervised_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = compute_unsupervised(str(raster), str(out_dir), n_clusters=5)
    stats = dict(raw.get("stats") or {})

    artifacts: dict[str, str] = {}
    for key in ("geotiff", "cluster_gpkg", "cluster_geojson"):
        if stats.get(key):
            artifacts[key] = str(stats[key])

    return ModelResult(
        stats=stats,
        logs=raw.get("logs") or "",
        artifacts=artifacts,
        primary_raster=raster.name,
    )


def _post_process_unsupervised(result: ModelResult, ctx: RunContext) -> PostProcessResult:
    cluster_gpkg = result.artifacts.get("cluster_gpkg") or result.stats.get("cluster_gpkg")
    if not cluster_gpkg:
        raise ValueError("Pipeline did not produce cluster polygons.")

    layers = load_city_layers(ctx.address, cache_dir=ctx.city_layers_cache)

    enriched = gpd.read_file(cluster_gpkg, layer="clusters")
    if enriched.empty:
        raise ValueError("Cluster polygon layer is empty.")

    # The rest of the GUI expects a city GeoPackage named tracts.gpkg and layer TRACT_LAYER.
    # We save cluster polygons there so the dashboard maps clusters instead of census tracts.
    out_gpkg = ctx.city_dir / "tracts.gpkg"
    enriched.to_file(out_gpkg, driver="GPKG", layer=TRACT_LAYER)

    bounds_gdf = enriched
    if bounds_gdf.crs is not None:
        bounds_gdf = bounds_gdf.to_crs("EPSG:4326")
    west, south, east, north = bounds_gdf.total_bounds

    dominant_cluster = result.stats.get("unsup_dominant_cluster")
    dominant_percent = result.stats.get("unsup_dominant_percent")

    stats_updates = {
        "cluster_polygon_features": int(len(enriched)),
        "unsup_dominant_cluster": dominant_cluster,
        "unsup_dominant_percent": dominant_percent,
        "unsup_cluster_display": "cluster_polygons",
    }

    return PostProcessResult(
        enriched_gdf=enriched,
        stats_updates=stats_updates,
        vector_fields=list(UNSUPERVISED_VECTOR_FIELDS),
        city_fields={
            "summary": layers.get("summary") or {},
            "map_layers": layers.get("map_layers") or {},
            "geocode": layers.get("geocode") or {},
            "bounds_wgs84": [float(west), float(south), float(east), float(north)],
        },
    )


UNSUPERVISED_MODEL = ModelSpec(
    id="unsupervised",
    label="Unsupervised Classification",
    description=(
        "QGIS-independent K-Means clustering for stacked multispectral GeoTIFFs. "
        "Displays classified cluster polygons directly on the map."
    ),
    input_schema=(
        InputField(
            name="stacked_raster",
            label="Stacked multispectral GeoTIFF",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint=(
                "Upload one stacked raster with 2+ bands, such as Blue, Green, Red, "
                "NIR, SWIR1, SWIR2. No training shapefile is required."
            ),
        ),
    ),
    dashboard="equity",
    vector_join="cluster_polygons",
    vector_fields=UNSUPERVISED_VECTOR_FIELDS,
    primary_metric="unsup_dominant_cluster",
    pick_primary=_pick_raster,
    run=_run_unsupervised,
    post_process=_post_process_unsupervised,
)
