"""Human-readable LST validation summaries for dashboard chat."""

from __future__ import annotations

from typing import Any


def format_validation_summary(validation: dict[str, Any] | None) -> str | None:
    if not validation or validation.get("skipped"):
        return None

    lines = [
        "LST validation (your air-temperature references vs satellite land-surface temperature):",
        (
            f"- Reference mean: {validation.get('reference_mean_C')}°C "
            f"({validation.get('n_reference_readings', 0)} readings)"
        ),
        f"- Satellite LST mean: {validation.get('lst_mean_C')}°C",
        f"- Bias (LST − reference): {validation.get('bias_C')}°C",
        f"- RMSE: {validation.get('rmse_C')}°C",
    ]
    if validation.get("mae_C") is not None:
        lines.append(f"- MAE: {validation['mae_C']}°C")

    regression = validation.get("regression")
    method = validation.get("regression_method") or (regression or {}).get("method")
    if regression:
        if method == "quantile_matched":
            lines.append(
                f"- Distribution comparison: R² {regression.get('r2')}, "
                f"RMSE {regression.get('rmse_C')}°C "
                "(quantile-matched; add lat/lon in CSV for station regression)"
            )
        else:
            lines.append(
                f"- Station regression: R² {regression.get('r2')}, "
                f"RMSE {regression.get('rmse_C')}°C "
                f"({regression.get('n_points', 0)} geolocated points)"
            )
    else:
        lines.append(
            "- Regression: add latitude/longitude columns to your ground-truth CSV "
            "for point-level validation."
        )

    lines.append(
        "- Interpretation: reference readings are air temperature; satellite values are "
        "land-surface temperature (LST). LST is typically several degrees warmer on sunny "
        "days, so a positive bias is expected—not a sign the retrieval failed."
    )
    return "\n".join(lines)


def validation_for_llm(validation: dict[str, Any] | None) -> dict[str, Any] | None:
    """Structured validation block safe to send to the LLM."""
    if not validation or validation.get("skipped"):
        return None
    slim: dict[str, Any] = {
        "reference_mean_C": validation.get("reference_mean_C"),
        "reference_temps_C": validation.get("reference_temps_C"),
        "lst_mean_C": validation.get("lst_mean_C"),
        "lst_median_C": validation.get("lst_median_C"),
        "bias_C": validation.get("bias_C"),
        "rmse_C": validation.get("rmse_C"),
        "mae_C": validation.get("mae_C"),
        "n_reference_readings": validation.get("n_reference_readings"),
        "n_pixels": validation.get("n_pixels"),
        "regression_method": validation.get("regression_method"),
        "interpretation": (
            "Reference readings are air temperature; satellite values are land-surface "
            "temperature (LST). Positive bias is expected on sunny days."
        ),
    }
    regression = validation.get("regression")
    if isinstance(regression, dict):
        slim["regression"] = {
            k: regression.get(k)
            for k in ("r2", "rmse_C", "mae_C", "bias_C", "slope", "intercept_C", "n_points", "method")
            if regression.get(k) is not None
        }
    return slim


def split_run_stats_for_chat(
    stats: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Drop nested blobs from run_stats before sending to chat."""
    if not stats:
        return {}, None
    cleaned = dict(stats)
    validation = cleaned.pop("validation", None)
    if isinstance(cleaned.get("class_counts"), dict):
        cleaned["class_counts"] = str(cleaned["class_counts"])
    return cleaned, validation if isinstance(validation, dict) else None
