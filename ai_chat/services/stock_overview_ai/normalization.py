"""Normalization helpers for company-analysis LLM payloads and evidence rows."""

import hashlib
from datetime import date, datetime

from django.utils import timezone

from ai_chat.models import CompanyAnalysisSummary

from .constants import (
    CAUSAL_CONFIDENCE,
    EVENT_DIRECTIONS,
    EVENT_TYPES,
    HORIZON_RELEVANCE,
    INITIAL_CAUSAL_WINDOW_LIMIT,
    THESIS_STATES,
)

def _parse_date(value):
    if isinstance(value, date):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None

def _iso_date(value):
    parsed = _parse_date(value)
    return parsed.isoformat() if parsed else None

def _clean_text(value, max_len=800):
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[: max_len - 3].rstrip() + "..."

def _as_list_of_text(values, *, max_items=8, max_item_len=240):
    rows = values if isinstance(values, list) else []
    out = []
    seen = set()
    for value in rows:
        text = _clean_text(value, max_len=max_item_len)
        if not text:
            continue
        lowered = text.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        out.append(text)
        if len(out) >= max_items:
            break
    return out

def _infer_event_direction(*, title, why_it_matters):
    text = f"{title or ''} {why_it_matters or ''}".lower()
    positive_hits = sum(
        token in text
        for token in (
            "beat",
            "growth",
            "raise",
            "upgrade",
            "launch",
            "partnership",
            "approval",
            "insider buy",
            "buyback",
            "record",
            "strong",
        )
    )
    negative_hits = sum(
        token in text
        for token in (
            "miss",
            "decline",
            "downgrade",
            "warning",
            "cut",
            "lawsuit",
            "investigation",
            "recall",
            "insider sell",
            "weak",
            "risk-off",
        )
    )
    if positive_hits and negative_hits:
        return "mixed"
    if positive_hits:
        return "positive"
    if negative_hits:
        return "negative"
    return "neutral"

def _infer_horizon_relevance(*, event_date, title, event_type):
    parsed_date = _parse_date(event_date)
    if parsed_date:
        age_days = max((timezone.now().date() - parsed_date).days, 0)
    else:
        age_days = 999

    headline = str(title or "").lower()
    if any(
        token in headline
        for token in ("earnings", "guidance", "filing", "insider", "downgrade", "upgrade", "warning")
    ):
        if age_days <= 20:
            return "high"
        if age_days <= 60:
            return "medium"
        return "low"

    if event_type in {"report", "filing", "insider"} and age_days <= 30:
        return "high"
    if age_days <= 7:
        return "high"
    if age_days <= 20:
        return "medium"
    if age_days <= 90:
        return "low"
    return "uncertain"

def _build_event_why_it_matters(*, title, event_type, source):
    normalized_title = _clean_text(title, max_len=220)
    source_label = _clean_text(source, max_len=80) or "source"
    if event_type in {"filing", "report"}:
        text = (
            f"A new {event_type} from {source_label} can reset near-term expectations for revenue, "
            f"margins, or guidance: {normalized_title}"
        )
    elif event_type == "news":
        text = (
            f"Company update from {source_label} that may influence demand, execution, or strategic positioning: "
            f"{normalized_title}"
        )
    elif event_type == "insider":
        text = (
            f"Insider transaction activity from {source_label} can signal management conviction or caution: "
            f"{normalized_title}"
        )
    elif event_type == "macro":
        text = (
            f"Macro headline from {source_label} that may affect risk appetite, discount rates, or sector demand: "
            f"{normalized_title}"
        )
    else:
        text = f"Potentially relevant event from {source_label}: {normalized_title}"
    return _clean_text(text, max_len=320)

def _sha256(text):
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def _normalize_event_type(value):
    candidate = str(value or "").strip().lower()
    return candidate if candidate in EVENT_TYPES else "other"

def _normalize_direction(value):
    candidate = str(value or "").strip().lower()
    return candidate if candidate in EVENT_DIRECTIONS else "neutral"

def _normalize_horizon_relevance(value):
    candidate = str(value or "").strip().lower()
    return candidate if candidate in HORIZON_RELEVANCE else "uncertain"

def _normalize_thesis_state(value):
    candidate = str(value or "").strip().lower()
    return candidate if candidate in THESIS_STATES else CompanyAnalysisSummary.THESIS_UNCERTAIN

def _normalize_confidence(value):
    candidate = str(value or "").strip().lower()
    return candidate if candidate in CAUSAL_CONFIDENCE else "low"

def _normalize_investment_profile(value):
    row = value if isinstance(value, dict) else {}
    return {
        "company_type": _clean_text(row.get("company_type"), max_len=100),
        "size_bucket": _clean_text(row.get("size_bucket"), max_len=80),
        "style": _clean_text(row.get("style"), max_len=80),
        "sector_theme": _as_list_of_text(row.get("sector_theme"), max_items=8, max_item_len=80),
        "cyclicality": _clean_text(row.get("cyclicality"), max_len=80),
        "risk_profile": _clean_text(row.get("risk_profile"), max_len=240),
    }

def _normalize_rolling_evidence_rows(rows, *, fallback_events=None, max_items=6):
    events = rows if isinstance(rows, list) else []
    fallback_rows = fallback_events if isinstance(fallback_events, list) else []
    fallback_by_title = {}
    for row in fallback_rows:
        if not isinstance(row, dict):
            continue
        title = _clean_text(row.get("title"), max_len=220)
        if not title:
            continue
        fallback_by_title[title.lower()] = row

    out = []
    seen = set()
    for row in events:
        normalized = None
        if isinstance(row, dict):
            title = _clean_text(row.get("title"), max_len=220)
            if title:
                normalized = {
                    "date": _iso_date(row.get("date")),
                    "title": title,
                    "type": _normalize_event_type(row.get("type")),
                    "why_it_matters": _clean_text(row.get("why_it_matters"), max_len=280) or title,
                    "direction": _normalize_direction(row.get("direction")),
                    "horizon_relevance_5_20d": _normalize_horizon_relevance(row.get("horizon_relevance_5_20d")),
                }
        else:
            title = _clean_text(row, max_len=220)
            if title:
                matched = fallback_by_title.get(title.lower())
                if matched:
                    normalized = {
                        "date": _iso_date(matched.get("date")),
                        "title": _clean_text(matched.get("title"), max_len=220),
                        "type": _normalize_event_type(matched.get("type")),
                        "why_it_matters": _clean_text(matched.get("why_it_matters"), max_len=280),
                        "direction": _normalize_direction(matched.get("direction")),
                        "horizon_relevance_5_20d": _normalize_horizon_relevance(
                            matched.get("horizon_relevance_5_20d")
                        ),
                    }
                else:
                    normalized = {
                        "date": None,
                        "title": title,
                        "type": "other",
                        "why_it_matters": title,
                        "direction": "uncertain",
                        "horizon_relevance_5_20d": "uncertain",
                    }
        if not normalized:
            continue
        dedupe_key = (normalized.get("title") or "").lower()
        if not dedupe_key or dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        out.append(normalized)
        if len(out) >= max_items:
            break
    return out

def _normalize_event_rows(rows, *, max_items):
    events = rows if isinstance(rows, list) else []
    out = []
    for row in events:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "date": _iso_date(row.get("date")),
                "title": _clean_text(row.get("title"), max_len=240),
                "type": _normalize_event_type(row.get("type")),
                "why_it_matters": _clean_text(row.get("why_it_matters"), max_len=380),
                "direction": _normalize_direction(row.get("direction")),
                "horizon_relevance_5_20d": _normalize_horizon_relevance(row.get("horizon_relevance_5_20d")),
            }
        )
        if len(out) >= max_items:
            break
    return [row for row in out if row["title"]]

def _normalize_causal_rows(rows, *, max_items):
    events = rows if isinstance(rows, list) else []
    out = []
    for row in events:
        if not isinstance(row, dict):
            continue
        out.append(
            {
                "window_start": _iso_date(row.get("window_start")),
                "window_end": _iso_date(row.get("window_end")),
                "what_happened": _clean_text(row.get("what_happened"), max_len=320),
                "why_it_likely_happened": _clean_text(row.get("why_it_likely_happened"), max_len=320),
                "supporting_evidence": _as_list_of_text(row.get("supporting_evidence"), max_items=4, max_item_len=180),
                "confidence": _normalize_confidence(row.get("confidence")),
            }
        )
        if len(out) >= max_items:
            break
    return [
        row
        for row in out
        if row["window_start"] or row["window_end"] or row["what_happened"]
    ]

def _summary_cutoff_fallback(context):
    return _parse_date((context.get("source_window") or {}).get("end")) or timezone.now().date()

def _normalize_initial_payload(payload, context):
    baseline = payload.get("baseline_memo") if isinstance(payload.get("baseline_memo"), dict) else {}
    rolling = payload.get("rolling_thesis") if isinstance(payload.get("rolling_thesis"), dict) else {}
    cutoff_fallback = _summary_cutoff_fallback(context)

    baseline_cutoff = _parse_date(baseline.get("cutoff_date")) or cutoff_fallback
    rolling_cutoff = _parse_date(rolling.get("cutoff_date")) or baseline_cutoff
    normalized_company_events = _normalize_event_rows(
        payload.get("recent_company_events"), max_items=10
    )
    normalized_macro_events = _normalize_event_rows(
        payload.get("recent_macro_events"), max_items=8
    )
    normalized_causal = _normalize_causal_rows(
        payload.get("causal_analysis"), max_items=8
    )
    rolling_evidence = _normalize_rolling_evidence_rows(
        rolling.get("most_relevant_evidence"),
        fallback_events=normalized_company_events + normalized_macro_events,
        max_items=6,
    )

    return {
        "baseline_company_overview": _clean_text(baseline.get("company_overview"), max_len=1200),
        "baseline_business_model": _clean_text(baseline.get("business_model"), max_len=1200),
        "baseline_business_keywords": _as_list_of_text(baseline.get("business_keywords"), max_items=12, max_item_len=80),
        "baseline_geography_keywords": _as_list_of_text(baseline.get("geography_keywords"), max_items=8, max_item_len=80),
        "baseline_risk_keywords": _as_list_of_text(baseline.get("risk_keywords"), max_items=12, max_item_len=80),
        "baseline_what_moves_stock": _as_list_of_text(baseline.get("what_usually_moves_the_stock"), max_items=8),
        "baseline_key_risk_reward_drivers": _as_list_of_text(baseline.get("key_risk_reward_drivers"), max_items=8),
        "baseline_sector_sensitivity": _clean_text(baseline.get("sector_sensitivity"), max_len=900),
        "baseline_investment_profile": _normalize_investment_profile(baseline.get("investment_profile")),
        "baseline_cutoff_date": baseline_cutoff,
        "rolling_thesis_summary": _clean_text(rolling.get("summary"), max_len=1600),
        "rolling_thesis_state": _normalize_thesis_state(rolling.get("state")),
        "rolling_cutoff_date": rolling_cutoff,
        "latest_material_company_events": normalized_company_events,
        "latest_material_macro_events": normalized_macro_events,
        "latest_causal_analysis": normalized_causal,
        "rolling_what_changed": _as_list_of_text(
            [
                f"{row.get('date') or 'recent'}: {row.get('title')}"
                for row in rolling_evidence
                if row.get("title")
            ],
            max_items=6,
        ),
        "rolling_new_catalysts": _as_list_of_text(rolling.get("new_catalysts"), max_items=5),
        "rolling_new_risks": _as_list_of_text(rolling.get("new_risks"), max_items=5),
        "rolling_most_relevant_evidence": rolling_evidence,
    }

def _normalize_incremental_payload(payload, summary, context):
    rolling = payload.get("rolling_thesis") if isinstance(payload.get("rolling_thesis"), dict) else {}
    previous_cutoff = _parse_date(payload.get("previous_cutoff_date")) or summary.rolling_cutoff_date or summary.baseline_cutoff_date
    new_cutoff = _parse_date(payload.get("new_cutoff_date")) or _summary_cutoff_fallback(context)

    normalized_evidence = _normalize_rolling_evidence_rows(
        rolling.get("most_relevant_evidence"),
        fallback_events=(context.get("company_events") or []) + (context.get("macro_events") or []),
        max_items=6,
    )

    return {
        "previous_cutoff_date": previous_cutoff,
        "rolling_cutoff_date": new_cutoff,
        "rolling_thesis_summary": _clean_text(rolling.get("summary"), max_len=1600),
        "rolling_thesis_state": _normalize_thesis_state(rolling.get("state")),
        "rolling_what_changed": _as_list_of_text(rolling.get("what_changed"), max_items=6),
        "rolling_new_catalysts": _as_list_of_text(rolling.get("new_catalysts"), max_items=5),
        "rolling_new_risks": _as_list_of_text(rolling.get("new_risks"), max_items=5),
        "rolling_most_relevant_evidence": normalized_evidence,
        "causal_analysis_additions": _normalize_causal_rows(
            payload.get("causal_analysis_additions"), max_items=6
        ),
    }

