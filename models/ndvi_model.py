"""NDVI model plugin — Landsat Red B4 + NIR B5 → tract zonal NDVI."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd

from backend.core.constants import RASTER_SUFFIXES, TRACT_LAYER
from backend.layers.orchestrator import (
    VECTOR_QUERY_FIELDS,
    city_cache_key,
    load_city_layers,
)
from backend.pipelines.ndvi_zonal import enrich_tracts_with_ndvi
from models.contract import (
    InputField,
    ModelResult,
    ModelSpec,
    PostProcessResult,
    RunContext,
)
from models.ndvi_core import compute_ndvi

NDVI_VECTOR_FIELDS = (
    *VECTOR_QUERY_FIELDS,
    "ndvi_mean",
    "ndvi_min",
    "ndvi_max",
    "ndvi_veg_pct",
    "ndvi_density",
)


def _looks_like_red_band(path: Path) -> bool:
    name = path.name.lower()
    return any(token in name for token in ("_sr_b4", "_b4", "b04", "red"))


def _looks_like_nir_band(path: Path) -> bool:
    name = path.name.lower()
    return any(token in name for token in ("_sr_b5", "_b5", "b05", "nir"))


def _pick_raster(paths: list[Path]) -> Path:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]
    if not rasters:
        raise ValueError("Upload Red Band B4 and NIR Band B5 GeoTIFF files.")
    for path in rasters:
        if _looks_like_red_band(path):
            return path
    return rasters[0]


def _pick_red_nir(paths: list[Path]) -> tuple[Path, Path]:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]

    red_candidates = [p for p in rasters if _looks_like_red_band(p)]
    nir_candidates = [p for p in rasters if _looks_like_nir_band(p)]

    if len(red_candidates) == 1 and len(nir_candidates) == 1:
        return red_candidates[0], nir_candidates[0]

    if len(rasters) >= 2:
        return rasters[0], rasters[1]

    raise ValueError("Upload two GeoTIFFs: Red Band B4 and NIR Band B5.")


def _load_tract_gdf(address: str, city_layers_cache: Path) -> gpd.GeoDataFrame:
    load_city_layers(address, cache_dir=city_layers_cache)
    cache_key = city_cache_key(address)
    geojson_path = city_layers_cache / "geojson" / f"{cache_key}.geojson"
    base_gpkg = city_layers_cache / "gpkg" / f"{cache_key}.gpkg"

    if geojson_path.exists():
        return gpd.read_file(geojson_path)

    if base_gpkg.exists():
        return gpd.read_file(base_gpkg, layer=TRACT_LAYER)

    raise FileNotFoundError("Census tract layer not found after city-layers load.")


def _run_ndvi(paths: list[Path], ctx: RunContext) -> ModelResult:
    red, nir = _pick_red_nir(paths)

    out_dir = ctx.city_dir / "ndvi_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = compute_ndvi(str(red), str(nir), str(out_dir))
    stats = dict(raw.get("stats") or {})
    stats["red_band"] = red.name
    stats["nir_band"] = nir.name

    artifacts: dict[str, str] = {}
    geotiff = stats.get("geotiff")
    if geotiff:
        artifacts["geotiff"] = str(geotiff)

    return ModelResult(
        stats=stats,
        logs=raw.get("logs") or "",
        artifacts=artifacts,
        primary_raster=red.name,
    )


def _post_process_ndvi(result: ModelResult, ctx: RunContext) -> PostProcessResult:
    geotiff = result.artifacts.get("geotiff") or result.stats.get("geotiff")
    if not geotiff:
        raise ValueError("NDVI pipeline did not produce a GeoTIFF.")

    layers = load_city_layers(ctx.address, cache_dir=ctx.city_layers_cache)
    tract_gdf = _load_tract_gdf(ctx.address, ctx.city_layers_cache)

    out_gpkg = ctx.city_dir / "tracts.gpkg"
    enriched = enrich_tracts_with_ndvi(
        tract_gdf,
        Path(geotiff),
        out_gpkg=out_gpkg,
    )

    stats_updates = dict(result.stats)
    tract_ndvi = enriched["ndvi_mean"].dropna()
    total_tracts = len(enriched)
    tracts_with_data = int(tract_ndvi.size)
    stats_updates["tracts_with_ndvi"] = tracts_with_data
    if total_tracts:
        stats_updates["tract_coverage_pct"] = round(100.0 * tracts_with_data / total_tracts, 1)

    if not tract_ndvi.empty:
        tract_mean = round(float(tract_ndvi.mean()), 3)
        stats_updates["ndvi_mean"] = tract_mean
        stats_updates["tract_mean_ndvi"] = tract_mean
        stats_updates["ndvi_min"] = round(float(tract_ndvi.min()), 3)
        stats_updates["ndvi_max"] = round(float(tract_ndvi.max()), 3)
    else:
        stats_updates["tract_zonal_warning"] = (
            "No NDVI values overlap census tracts — check that SR_B4 and SR_B5 "
            "cover the registered city and use the same Landsat scene."
        )
    if tracts_with_data and total_tracts and tracts_with_data / total_tracts < 0.35:
        stats_updates["tract_zonal_warning"] = (
            f"Only {tracts_with_data} of {total_tracts} tracts have NDVI "
            f"({stats_updates['tract_coverage_pct']}%) — the satellite tile may "
            "only partially cover this county."
        )

    west, south, east, north = enriched.to_crs("EPSG:4326").total_bounds

    return PostProcessResult(
        enriched_gdf=enriched,
        stats_updates=stats_updates,
        vector_fields=list(NDVI_VECTOR_FIELDS),
        city_fields={
            "summary": layers.get("summary") or {},
            "map_layers": layers.get("map_layers") or {},
            "geocode": layers.get("geocode") or {},
            "bounds_wgs84": [float(west), float(south), float(east), float(north)],
        },
    )


NDVI_MODEL = ModelSpec(
    id="ndvi",
    label="NDVI Vegetation Analysis",
    description=(
        "Calculates NDVI from Landsat Red Band B4 and NIR Band B5 surface reflectance "
        "and summarizes vegetation by census tract."
    ),
    input_schema=(
        InputField(
            name="red_band",
            label="Red Band B4",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload Landsat Collection 2 SR_B4 or HLS red band for the same scene as B5.",
        ),
        InputField(
            name="nir_band",
            label="NIR Band B5",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload Landsat Collection 2 SR_B5 or HLS NIR band for the same scene as B4.",
        ),
    ),
    dashboard="equity",
    vector_join="tract_zonal",
    vector_fields=NDVI_VECTOR_FIELDS,
    primary_metric="ndvi_mean",
    pick_primary=_pick_raster,
    run=_run_ndvi,
    post_process=_post_process_ndvi,
)
