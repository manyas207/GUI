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
from models.ndvi_core import compute_ndbi


NDBI_VECTOR_FIELDS = (
    *VECTOR_QUERY_FIELDS,
    "mean_ndbi",
    "ndbi_class",
)


def _pick_raster(paths: list[Path]) -> Path:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]
    if not rasters:
        raise ValueError("Upload NIR Band B5 and SWIR Band B6 GeoTIFF files.")
    return rasters[0]


def _pick_nir_swir(paths: list[Path]) -> tuple[Path, Path]:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]

    nir = None
    swir = None

    for p in rasters:
        name = p.name.upper()
        if "B5" in name or "B05" in name or "SR_B5" in name:
            nir = p
        elif "B6" in name or "B06" in name or "SR_B6" in name:
            swir = p

    if nir is None or swir is None:
        if len(rasters) >= 2:
            nir = rasters[0]
            swir = rasters[1]
        else:
            raise ValueError("Upload two GeoTIFFs: NIR Band B5 and SWIR Band B6.")

    return nir, swir


def _load_tract_gdf(address: str, city_layers_cache: Path) -> gpd.GeoDataFrame:
    load_city_layers(address, cache_dir=city_layers_cache)
    cache_key = city_cache_key(address)
    geojson_path = city_layers_cache / "geojson" / f"{cache_key}.geojson"
    base_gpkg = city_layers_cache / "gpkg" / f"{cache_key}.gpkg"

    if geojson_path.exists():
        return gpd.read_file(geojson_path)

    if base_gpkg.exists():
        return gpd.read_file(base_gpkg, layer=TRACT_LAYER)

    raise FileNotFoundError("Census tract layer not found.")


def _majority(values: np.ndarray) -> int | None:
    values = values[np.isfinite(values)]
    values = values[values > 0]

    if values.size == 0:
        return None

    unique, counts = np.unique(values.astype("uint8"), return_counts=True)
    return int(unique[np.argmax(counts)])


def _enrich_tracts_with_ndbi(
    tract_gdf: gpd.GeoDataFrame,
    ndbi_tif: Path,
    ndbi_class_tif: Path,
    out_gpkg: Path,
) -> gpd.GeoDataFrame:
    gdf = tract_gdf.copy()

    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")

    mean_ndbi_values = []
    class_values = []

    with rasterio.open(ndbi_tif) as ndbi_src, rasterio.open(ndbi_class_tif) as class_src:
        gdf_proj = gdf.to_crs(ndbi_src.crs)

        for geom in gdf_proj.geometry:
            if geom is None or geom.is_empty:
                mean_ndbi_values.append(None)
                class_values.append(None)
                continue

            try:
                ndbi_data, _ = mask(ndbi_src, [geom], crop=True, nodata=-9999.0)
                ndbi_band = ndbi_data[0].astype("float64")
                valid_ndbi = ndbi_band[(ndbi_band != -9999.0) & np.isfinite(ndbi_band)]

                if valid_ndbi.size:
                    mean_ndbi_values.append(round(float(valid_ndbi.mean()), 3))
                else:
                    mean_ndbi_values.append(None)

                class_data, _ = mask(class_src, [geom], crop=True, nodata=0)
                class_band = class_data[0].astype("float64")
                class_values.append(_majority(class_band))

            except Exception:
                mean_ndbi_values.append(None)
                class_values.append(None)

    gdf["mean_ndbi"] = mean_ndbi_values
    gdf["ndbi_class"] = class_values

    out_gpkg.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(out_gpkg, driver="GPKG", layer=TRACT_LAYER)

    return gdf


def _run_ndbi(paths: list[Path], ctx: RunContext) -> ModelResult:
    nir, swir = _pick_nir_swir(paths)

    out_dir = ctx.city_dir / "ndbi_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    raw = compute_ndbi(str(nir), str(swir), str(out_dir))
    stats = dict(raw.get("stats") or {})

    artifacts = {}

    if stats.get("geotiff"):
        artifacts["geotiff"] = str(stats["geotiff"])

    if stats.get("ndbi_geotiff"):
        artifacts["ndbi_geotiff"] = str(stats["ndbi_geotiff"])

    return ModelResult(
        stats=stats,
        logs=raw.get("logs") or "",
        artifacts=artifacts,
        primary_raster=nir.name,
    )


def _post_process_ndbi(
    result: ModelResult,
    ctx: RunContext,
) -> PostProcessResult:
    ndbi_class_tif = result.artifacts.get("geotiff") or result.stats.get("geotiff")
    ndbi_tif = result.artifacts.get("ndbi_geotiff") or result.stats.get("ndbi_geotiff")

    if not ndbi_class_tif or not ndbi_tif:
        raise ValueError("NDBI model did not produce required raster outputs.")

    layers = load_city_layers(ctx.address, cache_dir=ctx.city_layers_cache)
    tract_gdf = _load_tract_gdf(ctx.address, ctx.city_layers_cache)

    out_gpkg = ctx.city_dir / "tracts.gpkg"

    enriched = _enrich_tracts_with_ndbi(
        tract_gdf,
        Path(ndbi_tif),
        Path(ndbi_class_tif),
        out_gpkg,
    )

    stats_updates = {}

    values = enriched["mean_ndbi"].dropna()
    if not values.empty:
        stats_updates["mean_ndbi"] = round(float(values.mean()), 3)

    class_values = enriched["ndbi_class"].dropna()
    if not class_values.empty:
        unique, counts = np.unique(class_values.astype("uint8"), return_counts=True)
        stats_updates["dominant_builtup_class"] = int(unique[np.argmax(counts)])

    west, south, east, north = enriched.to_crs("EPSG:4326").total_bounds

    return PostProcessResult(
        enriched_gdf=enriched,
        stats_updates=stats_updates,
        vector_fields=list(NDBI_VECTOR_FIELDS),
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
    description="Calculates NDVI from NIR Band B5 and SWIR Band B6 and summarizes results by census tract.",
    input_schema=(
        InputField(
            name="nir_band",
            label="NIR Band B5",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload Landsat or HLS NIR Band B5/B05.",
        ),
        InputField(
            name="swir_band",
            label="SWIR Band B6",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload Landsat or HLS SWIR1 Band B6/B06.",
        ),
    ),
    dashboard="equity",
    vector_join="tract_zonal",
    vector_fields=NDBI_VECTOR_FIELDS,
    primary_metric="mean_ndbi",
    pick_primary=_pick_raster,
    run=_run_ndbi,
    post_process=_post_process_ndbi,
)