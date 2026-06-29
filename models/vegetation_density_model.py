from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.mask import mask

from backend.core.constants import RASTER_SUFFIXES, TRACT_LAYER
from backend.layers.orchestrator import (
    VECTOR_QUERY_FIELDS,
    city_cache_key,
    load_city_layers,
)
from models.contract import (
    InputField,
    ModelResult,
    ModelSpec,
    PostProcessResult,
    RunContext,
)
from models.vegetation_density_core import compute_vegetation_density


VEGETATION_DENSITY_VECTOR_FIELDS = (
    *VECTOR_QUERY_FIELDS,
    "veg_density_mean",
    "veg_density_mode",
    "mean_ndvi",
)


def _pick_raster(paths: list[Path]) -> Path:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]
    if not rasters:
        raise ValueError("Upload Red Band B4 and NIR Band B5 GeoTIFF files.")
    return rasters[0]


def _pick_red_nir(paths: list[Path]) -> tuple[Path, Path]:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]

    red = None
    nir = None

    for p in rasters:
        name = p.name.upper()
        if "B4" in name or "SR_B4" in name:
            red = p
        elif "B5" in name or "SR_B5" in name:
            nir = p

    if red is None or nir is None:
        if len(rasters) >= 2:
            red = rasters[0]
            nir = rasters[1]
        else:
            raise ValueError("Upload two GeoTIFFs: Red Band B4 and NIR Band B5.")

    return red, nir


def _load_tract_gdf(address: str, city_layers_cache: Path) -> gpd.GeoDataFrame:
    load_city_layers(address, cache_dir=city_layers_cache)
    cache_key = city_cache_key(address)
    geojson_path = city_layers_cache / "geojson" / f"{cache_key}.geojson"
    base_gpkg = city_layers_cache / "gpkg" / f"{cache_key}.gpkg"

    if geojson_path.exists():
        return gpd.read_file(geojson_path)

    if base_gpkg.exists():
        return gpd.read_file(base_gpkg, layer=TRACT_LAYER)

    raise FileNotFoundError(
        "Census tract layer not found. Check city name and Census API configuration."
    )


def _majority(values: np.ndarray) -> int | None:
    values = values[np.isfinite(values)]
    values = values[values > 0]
    if values.size == 0:
        return None

    unique, counts = np.unique(values.astype("uint8"), return_counts=True)
    return int(unique[np.argmax(counts)])


def _enrich_tracts_with_vegetation_density(
    tract_gdf: gpd.GeoDataFrame,
    vegetation_tif: Path,
    ndvi_tif: Path,
    out_gpkg: Path,
) -> gpd.GeoDataFrame:
    gdf = tract_gdf.copy()

    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")

    veg_means = []
    veg_modes = []
    ndvi_means = []

    with rasterio.open(vegetation_tif) as veg_src, rasterio.open(ndvi_tif) as ndvi_src:
        gdf_proj = gdf.to_crs(veg_src.crs)

        for geom in gdf_proj.geometry:
            if geom is None or geom.is_empty:
                veg_means.append(None)
                veg_modes.append(None)
                ndvi_means.append(None)
                continue

            try:
                veg_data, _ = mask(veg_src, [geom], crop=True, nodata=0)
                veg_band = veg_data[0].astype("float64")
                veg_valid = veg_band[veg_band > 0]

                if veg_valid.size:
                    veg_means.append(round(float(veg_valid.mean()), 3))
                    veg_modes.append(_majority(veg_valid))
                else:
                    veg_means.append(None)
                    veg_modes.append(None)

                ndvi_data, _ = mask(ndvi_src, [geom], crop=True, nodata=-9999.0)
                ndvi_band = ndvi_data[0].astype("float64")
                ndvi_valid = ndvi_band[(ndvi_band != -9999.0) & np.isfinite(ndvi_band)]

                if ndvi_valid.size:
                    ndvi_means.append(round(float(ndvi_valid.mean()), 3))
                else:
                    ndvi_means.append(None)

            except Exception:
                veg_means.append(None)
                veg_modes.append(None)
                ndvi_means.append(None)

    gdf["veg_density_mean"] = veg_means
    gdf["veg_density_mode"] = veg_modes
    gdf["mean_ndvi"] = ndvi_means

    out_gpkg.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(out_gpkg, driver="GPKG", layer=TRACT_LAYER)

    return gdf


def _run_vegetation_density(paths: list[Path], ctx: RunContext) -> ModelResult:
    red, nir = _pick_red_nir(paths)

    out_dir = ctx.city_dir / "vegetation_density_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = compute_vegetation_density(str(red), str(nir), str(out_dir))
    stats = dict(raw.get("stats") or {})

    artifacts = {}

    if stats.get("geotiff"):
        artifacts["geotiff"] = str(stats["geotiff"])

    if stats.get("ndvi_geotiff"):
        artifacts["ndvi_geotiff"] = str(stats["ndvi_geotiff"])

    return ModelResult(
        stats=stats,
        logs=raw.get("logs") or "",
        artifacts=artifacts,
        primary_raster=red.name,
    )


def _post_process_vegetation_density(
    result: ModelResult,
    ctx: RunContext,
) -> PostProcessResult:
    vegetation_tif = result.artifacts.get("geotiff") or result.stats.get("geotiff")
    ndvi_tif = result.artifacts.get("ndvi_geotiff") or result.stats.get("ndvi_geotiff")

    if not vegetation_tif or not ndvi_tif:
        raise ValueError("Vegetation Density model did not produce required raster outputs.")

    address = ctx.address
    layers = load_city_layers(address, cache_dir=ctx.city_layers_cache)
    tract_gdf = _load_tract_gdf(address, ctx.city_layers_cache)

    out_gpkg = ctx.city_dir / "tracts.gpkg"

    enriched = _enrich_tracts_with_vegetation_density(
        tract_gdf,
        Path(vegetation_tif),
        Path(ndvi_tif),
        out_gpkg=out_gpkg,
    )

    stats_updates = {}

    values = enriched["veg_density_mean"].dropna()
    if not values.empty:
        stats_updates["veg_density_mean"] = round(float(values.mean()), 3)

    ndvi_values = enriched["mean_ndvi"].dropna()
    if not ndvi_values.empty:
        stats_updates["mean_ndvi"] = round(float(ndvi_values.mean()), 3)

    mode_values = enriched["veg_density_mode"].dropna()
    if not mode_values.empty:
        unique, counts = np.unique(mode_values.astype("uint8"), return_counts=True)
        stats_updates["dominant_vegetation_class"] = int(unique[np.argmax(counts)])

    west, south, east, north = enriched.to_crs("EPSG:4326").total_bounds

    return PostProcessResult(
        enriched_gdf=enriched,
        stats_updates=stats_updates,
        vector_fields=list(VEGETATION_DENSITY_VECTOR_FIELDS),
        city_fields={
            "summary": layers.get("summary") or {},
            "map_layers": layers.get("map_layers") or {},
            "geocode": layers.get("geocode") or {},
            "bounds_wgs84": [float(west), float(south), float(east), float(north)],
        },
    )


VEGETATION_DENSITY_MODEL = ModelSpec(
    id="vegetation_density",
    label="Vegetation Density Analysis",
    description="Classifies vegetation density from Landsat Red Band B4 and NIR Band B5.",
    input_schema=(
        InputField(
            name="red_band",
            label="Red Band B4",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload Landsat Red Band B4.",
        ),
        InputField(
            name="nir_band",
            label="NIR Band B5",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload Landsat Near Infrared Band B5.",
        ),
    ),
    dashboard="equity",
    vector_join="tract_zonal",
    vector_fields=VEGETATION_DENSITY_VECTOR_FIELDS,
    primary_metric="mean_ndvi",
    pick_primary=_pick_raster,
    run=_run_vegetation_density,
    post_process=_post_process_vegetation_density,
)