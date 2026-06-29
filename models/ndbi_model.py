"""Model wiring for the NDBI built-up index analysis."""

from __future__ import annotations

from pathlib import Path

from backend.core.constants import RASTER_SUFFIXES
from models.contract import InputField, ModelResult, ModelSpec, PostProcessResult, RunContext
from models.ndbi_core import run_ndbi


def _looks_like_nir_band(path: Path) -> bool:
    name = path.name.lower()
    return any(token in name for token in ("_sr_b5", "_b5", "b05", "nir"))


def _looks_like_swir_band(path: Path) -> bool:
    name = path.name.lower()
    return any(token in name for token in ("_sr_b6", "_b6", "b06", "swir"))


def _pick_primary(paths: list[Path]) -> Path:
    rasters = [p for p in paths if p.suffix.lower() in RASTER_SUFFIXES]
    if len(rasters) < 2:
        raise ValueError("Upload two GeoTIFFs for NDBI: NIR band B5 and SWIR band B6.")

    nir_candidates = [p for p in rasters if _looks_like_nir_band(p)]
    swir_candidates = [p for p in rasters if _looks_like_swir_band(p)]

    if not nir_candidates or not swir_candidates:
        names = ", ".join(p.name for p in rasters)
        raise ValueError(
            "Could not identify NIR B5 and SWIR B6 from uploaded filenames. "
            f"Uploaded: {names}"
        )

    return nir_candidates[0]


def _run_ndbi(paths: list[Path], ctx: RunContext) -> ModelResult:
    if len(paths) < 2:
        raise ValueError("Upload two GeoTIFFs for NDBI: NIR band B5 and SWIR band B6.")

    nir_path = next((p for p in paths if _looks_like_nir_band(p)), None)
    swir_path = next((p for p in paths if _looks_like_swir_band(p)), None)
    if nir_path is None or swir_path is None:
        raise ValueError("Could not identify NIR B5 and SWIR B6 from uploaded filenames.")

    out_dir = ctx.city_dir / "ndbi_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    result = run_ndbi(str(nir_path), str(swir_path), str(out_dir))
    stats = dict(result.get("stats") or {})
    stats["nir_band"] = nir_path.name
    stats["swir_band"] = swir_path.name

    return ModelResult(
        stats=stats,
        artifacts={
            "geotiff": result["raster_path"],
            "vector": result["vector_path"],
        },
        primary_raster=nir_path.name,
    )


def _post_process_ndbi(result: ModelResult, ctx: RunContext) -> PostProcessResult:
    vector_fields = ["zone_id", "zone_label", "area_km2", "mean_ndbi"]
    return PostProcessResult(
        stats_updates=result.stats,
        vector_fields=vector_fields,
        city_fields={"summary": {}, "map_layers": {}, "geocode": {}},
    )


NDBI_MODEL = ModelSpec(
    id="ndbi",
    label="NDBI – Urban Built-Up Index",
    description=(
        "Compute NDBI from Landsat NIR B5 and SWIR B6 GeoTIFFs, then summarize built-up intensity zones."
    ),
    input_schema=(
        InputField(
            name="nir_band_b5",
            label="NIR Band (B5)",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload the Landsat NIR surface reflectance band, usually *_SR_B5.TIF.",
        ),
        InputField(
            name="swir_band_b6",
            label="SWIR Band (B6)",
            required=True,
            accept=".tif,.tiff,.geotiff,.gtiff",
            hint="Upload the Landsat SWIR1 surface reflectance band, usually *_SR_B6.TIF.",
        ),
    ),
    dashboard="equity",
    vector_join="none",
    vector_fields=("zone_id", "zone_label", "area_km2", "mean_ndbi"),
    primary_metric="mean_ndbi",
    pick_primary=_pick_primary,
    run=_run_ndbi,
    post_process=_post_process_ndbi,
)
