"""Follow-up Q&A on the dashboard using tract/city context and an LLM."""

import json
import os

from backend.chat.equity_burden import format_equity_burden_answer, is_equity_burden_question
from backend.chat.layer_correlation import format_correlation_answer, is_correlation_question
from backend.chat.ollama import chat
from backend.chat.prompts import system_prompt_for_model
from backend.chat.validation_format import validation_for_llm
from backend.core.json_util import to_json_safe


def _system_prompt(context: dict) -> str:
    return system_prompt_for_model(context.get("analysis_model"))


def _use_llm_for_equity() -> bool:
    return os.environ.get("EQUITY_CHAT_USE_LLM", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _is_validation_question(question: str) -> bool:
    q = question.lower()
    return any(
        kw in q
        for kw in (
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
        )
    )


def _format_stat_line(key: str, value: object) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, (dict, list)):
        return None
    return f"- {key.replace('_', ' ')}: {value}"


def _fallback_answer(question: str, context: dict) -> str:
    """Simple stat listing when Ollama is unreachable."""
    equity_answer = format_equity_burden_answer(context.get("equity_burden") or {})
    if equity_answer:
        return equity_answer

    correlation_answer = format_correlation_answer(context.get("layer_correlations") or {})
    if correlation_answer and is_correlation_question(question):
        return correlation_answer

    validation_answer = context.get("validation_summary")
    if _is_validation_question(question) and validation_answer:
        return validation_answer

    model = (context.get("analysis_model") or "").strip().lower()
    dashboard_label = (
        "OBIA land-cover dashboard" if model == "obia" else "equity dashboard"
    )
    parts = [f"Based on the {dashboard_label}:"]
    stats = context.get("stats") or {}
    if stats:
        for key, value in stats.items():
            line = _format_stat_line(key, value)
            if line:
                parts.append(line)
    else:
        parts.append("- No stats available.")

    if validation_answer:
        parts.append("")
        parts.append(validation_answer)

    comparison = context.get("city_comparison")
    if comparison and comparison.get("summary"):
        parts.append(f"\nCity comparison: {comparison['summary']}")

    tract = context.get("tract_query")
    if tract and tract.get("summary") and not tract.get("skipped"):
        parts.append(f"\nTract query: {tract['summary']}")

    if len(parts) <= 2 and validation_answer:
        return validation_answer

    parts.append(
        f"\nRegarding your question ({question!r}): "
        "The chat model is offline, so this is a summary from dashboard data. "
        "Start Ollama for fuller answers, or scroll below the map for validation charts."
    )
    return "\n".join(parts)


def _slim_project_cities(project_cities: list[dict] | None) -> list[dict] | None:
    if not project_cities:
        return project_cities
    from backend.chat.validation_format import validation_for_llm

    slimmed: list[dict] = []
    for entry in project_cities:
        row = dict(entry)
        run_stats = dict(row.get("run_stats") or {})
        validation = run_stats.pop("validation", None)
        row["run_stats"] = run_stats
        llm_val = validation_for_llm(validation if isinstance(validation, dict) else None)
        if llm_val:
            row["validation"] = llm_val
        slimmed.append(row)
    return slimmed


def _llm_context(context: dict) -> dict:
    """Drop fields that cause the LLM to ignore equity_burden rankings."""
    from backend.chat.validation_format import validation_for_llm

    payload = {
        "model": context.get("model"),
        "summary": context.get("summary"),
        "equity_burden": context.get("equity_burden"),
        "layer_correlations": context.get("layer_correlations"),
        "tract_query": context.get("tract_query"),
        "city_comparison": context.get("city_comparison"),
        "project_id": context.get("project_id"),
        "project_cities": _slim_project_cities(context.get("project_cities")),
        "demo_cities": context.get("demo_cities"),
        "demo_overview": context.get("demo_overview"),
        "analysis_model": context.get("analysis_model"),
        "logs": (context.get("logs") or "")[:4000],
        "raster": context.get("raster"),
    }
    if not context.get("equity_burden") and not context.get("layer_correlations"):
        payload["stats"] = context.get("stats")
    validation = context.get("validation")
    if not validation and isinstance(context.get("stats"), dict):
        validation = context["stats"].get("validation")
    llm_validation = validation_for_llm(validation if isinstance(validation, dict) else None)
    if llm_validation:
        payload["validation"] = llm_validation
    if context.get("validation_summary"):
        payload["validation_summary"] = context.get("validation_summary")
    return payload


def answer_about_dashboard(question: str, context: dict) -> str:
    question = question.strip()
    if not question:
        raise ValueError("Question is required.")

    equity = context.get("equity_burden")
    if is_equity_burden_question(question) and equity:
        equity_answer = format_equity_burden_answer(equity)
        if equity_answer and not _use_llm_for_equity():
            return equity_answer

    context_block = json.dumps(to_json_safe(_llm_context(context)), indent=2)
    user_content = f"Dashboard context:\n{context_block}\n\nQuestion: {question}"
    if is_correlation_question(question) and context.get("layer_correlations"):
        user_content += (
            "\n\nWrite an interpretive answer in prose (no bullet lists of statistics). "
            "Lead with what the patterns mean for this city; use the narrative_lead "
            "and interpretation fields in layer_correlations."
        )
    if context.get("validation_summary") or context.get("validation"):
        user_content += (
            "\n\nIf the question concerns accuracy, ground truth, bias, RMSE, or validation, "
            "use validation_summary and the validation block. Remember: reference readings are "
            "air temperature; satellite values are land-surface temperature. A positive bias "
            "is expected on sunny days."
        )
        if _is_validation_question(question):
            user_content += " Lead with validation metrics and explain them for a non-expert reader."

    try:
        llm_answer = chat(
            [
                {"role": "system", "content": _system_prompt(context)},
                {"role": "user", "content": user_content},
            ]
        ).strip()
        if (
            is_equity_burden_question(question)
            and equity
            and not _use_llm_for_equity()
        ):
            equity_answer = format_equity_burden_answer(equity)
            if equity_answer:
                return equity_answer
        return llm_answer
    except ConnectionError:
        return _fallback_answer(question, context)
