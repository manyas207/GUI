"""LST validation plots and metrics from user ground-truth data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.transform import rowcol
from scipy import stats

from backend.validation.ground_truth import normalize_ground_truth
from backend.validation.plot_labels import short_scene_label
from models.lst_core import (
    BOXPLOT_SAMPLE,
    compute_offsets,
    offset_summary,
    plot_validation_boxplot,
)

RNG = np.random.default_rng(42)


def _sample_lst_at_points(geotiff: Path, points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sampled: list[dict[str, Any]] = []
    with rasterio.open(geotiff) as src:
        for pt in points:
            lat = pt.get("latitude")
            lon = pt.get("longitude")
            if lat is None or lon is None:
                continue
            try:
                rows, cols = rowcol(src.transform, lon, lat)
                row_i = int(rows[0]) if hasattr(rows, "__len__") else int(rows)
                col_i = int(cols[0]) if hasattr(cols, "__len__") else int(cols)
                if not (0 <= row_i < src.height and 0 <= col_i < src.width):
                    continue
                val = float(src.read(1, window=((row_i, row_i + 1), (col_i, col_i + 1)))[0, 0])
                if val <= -9000 or np.isnan(val):
                    continue
                sampled.append(
                    {
                        **pt,
                        "lst_C": round(val, 2),
                    }
                )
            except Exception:
                continue
    return sampled


def plot_validation_regression(
    pairs: list[dict[str, Any]],
    output_path: Path,
    *,
    method: str = "station",
    ref_mean_C: float | None = None,
) -> dict[str, float] | None:
    if len(pairs) < 2:
        return None

    observed = np.array([p["temperature_C"] for p in pairs], dtype=float)
    predicted = np.array([p["lst_C"] for p in pairs], dtype=float)

    slope, intercept, r_value, _p, _stderr = stats.linregress(observed, predicted)
    rmse = float(np.sqrt(np.mean((predicted - observed) ** 2)))
    mae = float(np.mean(np.abs(predicted - observed)))
    bias = float(np.mean(predicted - observed))
    r2 = float(r_value**2)

    fig, ax = plt.subplots(figsize=(9, 8))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#fafafa")

    ax.scatter(
        observed,
        predicted,
        c="#4A90D9",
        s=90,
        alpha=0.9,
        edgecolors="#1a3a5c",
        linewidths=1.0,
        zorder=3,
    )
    x_line = np.linspace(observed.min(), observed.max(), 100)
    ax.plot(x_line, intercept + slope * x_line, color="#E07A5F", linewidth=2.2, label="Best-fit line", zorder=2)
    lim_min = min(observed.min(), predicted.min()) - 1.5
    lim_max = max(observed.max(), predicted.max()) + 1.5
    ax.plot([lim_min, lim_max], [lim_min, lim_max], "--", color="#2d6a4f", linewidth=1.8, label="Perfect match (1:1)", zorder=1)

    for i, pt in enumerate(pairs):
        label = pt.get("label") or f"Point {i + 1}"
        ax.annotate(
            label,
            (pt["temperature_C"], pt["lst_C"]),
            textcoords="offset points",
            xytext=(6, 6),
            fontsize=9,
            color="#1a3a5c",
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor="#ccd6e0", alpha=0.9),
        )

    if method == "quantile_matched":
        title = "Your air-temperature readings vs satellite LST"
        subtitle = (
            "Each dot pairs one of your reference readings (horizontal axis) with a matching "
            "percentile of the satellite land-surface temperatures in this scene (vertical axis). "
            "Upload latitude/longitude in your CSV for true station-by-station regression."
        )
        xlabel = "Your reference reading — air temperature (°C)"
        ylabel = "Matched satellite LST percentile (°C)"
    else:
        title = "Station readings vs satellite LST at each location"
        subtitle = (
            "Each dot compares your reference reading at a GPS location to the satellite "
            "pixel at that same spot."
        )
        xlabel = "Your reference reading — air temperature (°C)"
        ylabel = "Satellite LST at station location (°C)"

    fig.suptitle(title, fontsize=14, fontweight="bold", y=0.98)
    fig.text(0.5, 0.915, subtitle, ha="center", va="top", fontsize=9.5, color="#444", wrap=True)

    ax.set_xlabel(xlabel, fontsize=11, labelpad=8)
    ax.set_ylabel(ylabel, fontsize=11, labelpad=8)

    ref_note = f"Reference mean: {ref_mean_C:.1f}°C" if ref_mean_C is not None else ""
    stats_lines = [
        f"R² = {r2:.3f}",
        f"RMSE = {rmse:.2f}°C",
        f"Bias = {bias:+.2f}°C",
    ]
    if ref_note:
        stats_lines.insert(0, ref_note)
    ax.text(
        0.02,
        0.98,
        "\n".join(stats_lines),
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=9.5,
        bbox=dict(boxstyle="round,pad=0.45", facecolor="white", edgecolor="#ccd6e0", alpha=0.95),
    )

    ax.legend(loc="lower right", framealpha=0.95, fontsize=9)
    ax.grid(True, alpha=0.35)
    ax.set_aspect("equal", adjustable="box")

    plt.subplots_adjust(top=0.78, bottom=0.12)
    fig.savefig(output_path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)

    return {
        "r2": round(r2, 4),
        "rmse_C": round(rmse, 3),
        "mae_C": round(mae, 3),
        "bias_C": round(bias, 3),
        "slope": round(float(slope), 4),
        "intercept_C": round(float(intercept), 3),
        "n_points": len(pairs),
    }


def plot_quantile_regression(
    ref_temps: list[float],
    lst_valid_1d: np.ndarray,
    output_path: Path,
    *,
    ref_mean_C: float | None = None,
) -> dict[str, float] | None:
    """Match reference readings to LST quantiles when station coordinates are missing."""
    if len(ref_temps) < 2 or lst_valid_1d.size < 2:
        return None

    ref_sorted = np.sort(np.asarray(ref_temps, dtype=float))
    n = len(ref_sorted)
    probs = (np.arange(n) + 0.5) / n
    lst_quantiles = np.quantile(lst_valid_1d, probs)
    pairs = [
        {
            "temperature_C": float(ref_val),
            "lst_C": float(lst_val),
            "label": f"Reading {i + 1}\n({ref_val:.1f}°C)",
        }
        for i, (ref_val, lst_val) in enumerate(zip(ref_sorted, lst_quantiles))
    ]
    if n == 2:
        pairs[0]["label"] = f"Cooler reading\n({ref_sorted[0]:.1f}°C)"
        pairs[1]["label"] = f"Warmer reading\n({ref_sorted[1]:.1f}°C)"
    elif n <= 4:
        for i, pair in enumerate(pairs):
            pair["label"] = f"Reading {i + 1}\n({ref_sorted[i]:.1f}°C)"

    summary = plot_validation_regression(
        pairs,
        output_path,
        method="quantile_matched",
        ref_mean_C=ref_mean_C,
    )
    if summary:
        summary["method"] = "quantile_matched"
    return summary


def validate_lst_retrieval(
    *,
    lst_geotiff: Path,
    lst_valid_1d: np.ndarray,
    ground_truth: dict[str, Any] | None,
    out_dir: Path,
    scene_label: str,
) -> dict[str, Any]:
    """Build boxplot + regression charts from user-supplied reference temperatures."""
    gt = normalize_ground_truth(ground_truth)
    ref_temps = gt.get("ref_temps_C") or []
    points = gt.get("points") or []

    if not ref_temps:
        return {"skipped": True, "reason": "No ground truth temperatures provided."}

    out_dir.mkdir(parents=True, exist_ok=True)
    ref_mean = float(np.mean(ref_temps))
    offsets = compute_offsets(lst_valid_1d, ref_mean)
    box_summary = offset_summary(offsets)

    from models.lst_core import PipelineResult

    pseudo_result = PipelineResult(
        label=short_scene_label(scene_label),
        lst_2d=np.ma.array([]),
        lst_valid_1d=lst_valid_1d,
        ref_mean_C=ref_mean,
        ref_temps_C=ref_temps,
        median_lst_C=float(np.median(lst_valid_1d)),
        mean_lst_C=float(np.mean(lst_valid_1d)),
        geotiff_path=lst_geotiff,
    )

    boxplot_path = out_dir / "validation_boxplot.png"
    plot_validation_boxplot(
        [pseudo_result],
        [offsets],
        boxplot_path,
        show=False,
        ref_mean_C=ref_mean,
        ref_readings=ref_temps,
    )

    regression_summary = None
    regression_path = None
    regression_method = None
    geo_points = [p for p in points if p.get("latitude") is not None and p.get("longitude") is not None]
    if geo_points and lst_geotiff.exists():
        sampled = _sample_lst_at_points(lst_geotiff, geo_points)
        if len(sampled) >= 2:
            regression_path = out_dir / "validation_regression.png"
            regression_summary = plot_validation_regression(
                sampled,
                regression_path,
                method="station",
                ref_mean_C=ref_mean,
            )
            if regression_summary:
                regression_summary["method"] = "station"

    if regression_summary is None and len(ref_temps) >= 2:
        regression_path = out_dir / "validation_regression.png"
        regression_summary = plot_quantile_regression(
            ref_temps, lst_valid_1d, regression_path, ref_mean_C=ref_mean
        )
        if regression_summary:
            regression_method = "quantile_matched"

    note = (
        "Offsets compare satellite land-surface temperature (LST) to your air-temperature "
        "reference readings. LST is typically several degrees warmer than air temp on "
        "sunny days, so a positive bias is normal—not an error. Station regression uses "
        "CSV latitude/longitude when provided; otherwise the regression chart "
        "quantile-matches your readings to the LST distribution."
    )

    summary = {
        "skipped": False,
        "source": gt.get("source") or "user",
        "n_reference_readings": len(ref_temps),
        "reference_mean_C": round(ref_mean, 2),
        "reference_temps_C": ref_temps,
        "lst_mean_C": round(float(np.mean(lst_valid_1d)), 2),
        "lst_median_C": round(float(np.median(lst_valid_1d)), 2),
        "bias_C": round(box_summary["mean"], 3),
        "rmse_C": round(box_summary["rmse"], 3),
        "mae_C": round(box_summary["mae"], 3),
        "n_pixels": int(lst_valid_1d.size),
        "boxplot_sample": min(int(lst_valid_1d.size), BOXPLOT_SAMPLE),
        "boxplot_url": "validation_boxplot.png",
        "regression": regression_summary,
        "regression_url": "validation_regression.png" if regression_summary else None,
        "regression_method": regression_method or (
            regression_summary.get("method") if regression_summary else None
        ),
        "note": note,
    }

    (out_dir / "validation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
