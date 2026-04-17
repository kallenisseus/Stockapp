import hashlib
import json
import logging
import re
import time
from datetime import date, datetime, timedelta

from django.db import transaction
from django.utils import timezone

from ai_chat.models import CompanyAnalysisSummary, CompanyAnalysisSummaryVersion
from news.models import CompanyIntelligenceItem, GlobalIntelligenceItem
from stocks.models import StoredPriceBar
from stocks.services.ai_context import build_stock_ai_context

from .openai_client import OpenAIChatError, openai_chat_completion

logger = logging.getLogger(__name__)

INITIAL_COMPANY_NEWS_LIMIT = 5
INITIAL_REPORTS_LIMIT = 2
INITIAL_INSIDER_CLUSTER_LIMIT = 2
INITIAL_MACRO_LIMIT = 3
INITIAL_CAUSAL_WINDOW_LIMIT = 5

INCREMENTAL_COMPANY_NEWS_LIMIT = 3
INCREMENTAL_REPORTS_LIMIT = 2
INCREMENTAL_INSIDER_CLUSTER_LIMIT = 2
INCREMENTAL_MACRO_LIMIT = 2
INCREMENTAL_CAUSAL_WINDOW_LIMIT = 3

MAX_CANDIDATE_INSIDER_ROWS = 24
MAX_CANDIDATE_GLOBAL_ROWS = 40
INSIDER_CLUSTER_WINDOW_DAYS = 7

THESIS_STATES = {
    CompanyAnalysisSummary.THESIS_STRENGTHENING,
    CompanyAnalysisSummary.THESIS_STABLE,
    CompanyAnalysisSummary.THESIS_WEAKENING,
    CompanyAnalysisSummary.THESIS_MIXED,
    CompanyAnalysisSummary.THESIS_UNCERTAIN,
}
EVENT_DIRECTIONS = {"positive", "negative", "mixed", "neutral", "uncertain"}
HORIZON_RELEVANCE = {"high", "medium", "low", "uncertain"}
EVENT_TYPES = {"news", "report", "filing", "insider", "macro", "other"}
CAUSAL_CONFIDENCE = {"high", "medium", "low"}
DEFAULT_FALLBACK_MODEL_NAME = "deterministic_fallback"

INITIAL_ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "baseline_memo": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "company_overview": {"type": "string"},
                "business_model": {"type": "string"},
                "what_usually_moves_the_stock": {"type": "array", "items": {"type": "string"}},
                "key_risk_reward_drivers": {"type": "array", "items": {"type": "string"}},
                "sector_sensitivity": {"type": "string"},
                "cutoff_date": {"type": "string"},
            },
            "required": [
                "company_overview",
                "business_model",
                "what_usually_moves_the_stock",
                "key_risk_reward_drivers",
                "sector_sensitivity",
                "cutoff_date",
            ],
        },
        "recent_company_events": {"type": "array", "items": {"type": "object"}},
        "recent_macro_events": {"type": "array", "items": {"type": "object"}},
        "causal_analysis": {"type": "array", "items": {"type": "object"}},
        "rolling_thesis": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary": {"type": "string"},
                "state": {"type": "string"},
                "new_catalysts": {"type": "array", "items": {"type": "string"}},
                "new_risks": {"type": "array", "items": {"type": "string"}},
                "most_relevant_evidence": {"type": "array", "items": {"type": "string"}},
                "cutoff_date": {"type": "string"},
            },
            "required": [
                "summary",
                "state",
                "new_catalysts",
                "new_risks",
                "most_relevant_evidence",
                "cutoff_date",
            ],
        },
    },
    "required": [
        "baseline_memo",
        "recent_company_events",
        "recent_macro_events",
        "causal_analysis",
        "rolling_thesis",
    ],
}

INCREMENTAL_ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "previous_cutoff_date": {"type": "string"},
        "new_cutoff_date": {"type": "string"},
        "rolling_thesis": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary": {"type": "string"},
                "state": {"type": "string"},
                "what_changed": {"type": "array", "items": {"type": "string"}},
                "new_catalysts": {"type": "array", "items": {"type": "string"}},
                "new_risks": {"type": "array", "items": {"type": "string"}},
                "most_relevant_evidence": {"type": "array", "items": {"type": "object"}},
            },
            "required": [
                "summary",
                "state",
                "what_changed",
                "new_catalysts",
                "new_risks",
                "most_relevant_evidence",
            ],
        },
        "causal_analysis_additions": {"type": "array", "items": {"type": "object"}},
    },
    "required": [
        "previous_cutoff_date",
        "new_cutoff_date",
        "rolling_thesis",
        "causal_analysis_additions",
    ],
}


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


def _sha256(text):
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _serialize_company_intelligence(row, *, event_type):
    why_it_matters = _clean_text(row.title, max_len=260)
    return {
        "date": _iso_date(row.item_date),
        "title": row.title,
        "type": event_type,
        "source": row.source,
        "url": row.url,
        "why_it_matters": why_it_matters,
        "direction": _infer_event_direction(title=row.title, why_it_matters=why_it_matters),
        "horizon_relevance_5_20d": _infer_horizon_relevance(
            event_date=row.item_date,
            title=row.title,
            event_type=event_type,
        ),
    }


def _serialize_global_intelligence(row):
    why_it_matters = _clean_text(row.impact_summary or row.summary or row.title, max_len=320)
    return {
        "date": _iso_date(row.item_date),
        "title": row.title,
        "type": "macro",
        "source": row.source,
        "url": row.url,
        "why_it_matters": why_it_matters,
        "direction": _infer_event_direction(title=row.title, why_it_matters=why_it_matters),
        "horizon_relevance_5_20d": _infer_horizon_relevance(
            event_date=row.item_date,
            title=row.title,
            event_type="macro",
        ),
        "category": row.category,
    }


def _company_keyword_set(company):
    fields = [
        company.ticker,
        company.name,
        company.sector,
        company.market,
        company.country,
    ]
    tokens = set()
    for field in fields:
        for token in re.findall(r"[a-z0-9]{3,}", str(field or "").lower()):
            tokens.add(token)
    tokens.add((company.ticker or "").lower())
    return {token for token in tokens if token}


def _is_global_event_relevant(item, company_keywords):
    text = " ".join(
        [
            str(item.title or ""),
            str(item.summary or ""),
            str(item.impact_summary or ""),
            str(item.source or ""),
        ]
    ).lower()
    if item.category == GlobalIntelligenceItem.CATEGORY_MARKET:
        return True
    return any(keyword and keyword in text for keyword in company_keywords)


def _build_insider_trade_clusters(rows, *, max_clusters):
    if not rows:
        return []

    clusters = []
    current_cluster = {
        "start": rows[0].item_date,
        "end": rows[0].item_date,
        "rows": [rows[0]],
    }

    for row in rows[1:]:
        row_date = row.item_date
        end_date = current_cluster["end"]
        if (
            row_date
            and end_date
            and abs((end_date - row_date).days) <= INSIDER_CLUSTER_WINDOW_DAYS
        ):
            current_cluster["rows"].append(row)
            current_cluster["end"] = min(row_date, end_date)
            current_cluster["start"] = max(row_date, current_cluster["start"])
        else:
            clusters.append(current_cluster)
            current_cluster = {
                "start": row.item_date,
                "end": row.item_date,
                "rows": [row],
            }
    clusters.append(current_cluster)

    out = []
    for cluster in clusters[:max_clusters]:
        titles = [row.title for row in cluster["rows"] if row.title]
        lower_titles = " ".join(title.lower() for title in titles)
        buy_hits = lower_titles.count("buy")
        sell_hits = lower_titles.count("sell")
        if buy_hits > sell_hits:
            direction = "positive"
            net_signal = "net insider buying"
        elif sell_hits > buy_hits:
            direction = "negative"
            net_signal = "net insider selling"
        else:
            direction = "mixed"
            net_signal = "mixed insider flow"

        out.append(
            {
                "date": _iso_date(cluster["start"] or cluster["end"]),
                "window_start": _iso_date(cluster["end"]),
                "window_end": _iso_date(cluster["start"]),
                "title": f"Insider activity cluster ({len(cluster['rows'])} filings)",
                "type": "insider",
                "why_it_matters": f"{net_signal} across {len(cluster['rows'])} recent insider disclosures.",
                "direction": direction,
                "horizon_relevance_5_20d": _infer_horizon_relevance(
                    event_date=cluster["start"] or cluster["end"],
                    title="insider activity cluster",
                    event_type="insider",
                ),
                "notable_titles": _as_list_of_text(titles, max_items=2, max_item_len=220),
            }
        )
    return out


def _build_price_move_windows(company, *, since_date, limit, company_events, macro_events):
    queryset = StoredPriceBar.objects.filter(
        company=company,
        granularity=StoredPriceBar.GRANULARITY_DAILY,
    )
    if since_date:
        queryset = queryset.filter(bar_date__gt=since_date - timedelta(days=1))

    bars = list(
        queryset.order_by("bar_date").values("bar_date", "close", "high", "low")
    )
    if len(bars) < 2:
        return []

    company_events_by_date = {}
    for event in company_events + macro_events:
        event_date = _parse_date(event.get("date"))
        if not event_date:
            continue
        company_events_by_date.setdefault(event_date, []).append(event)

    out = []
    for index in range(1, len(bars)):
        prev_bar = bars[index - 1]
        bar = bars[index]
        prev_close = float(prev_bar["close"] or 0)
        if prev_close <= 0:
            continue
        close = float(bar["close"] or 0)
        high = float(bar["high"] or close)
        low = float(bar["low"] or close)
        move_pct = ((close - prev_close) / prev_close) * 100.0
        range_pct = ((high - low) / prev_close) * 100.0

        if abs(move_pct) < 4.0 and range_pct < 6.0:
            continue

        bar_date = bar["bar_date"]
        evidence = []
        for offset in range(0, 3):
            candidate_date = bar_date - timedelta(days=offset)
            for event in company_events_by_date.get(candidate_date, []):
                evidence.append(event.get("title") or "")
        evidence = _as_list_of_text(evidence, max_items=3, max_item_len=180)
        if not evidence:
            evidence = ["No directly matching same-week headline was found in stored evidence."]

        out.append(
            {
                "window_start": _iso_date(prev_bar["bar_date"]),
                "window_end": _iso_date(bar_date),
                "what_happened": f"Daily close moved {move_pct:.2f}% with intraday range {range_pct:.2f}%.",
                "why_it_likely_happened": "Recent company or macro headlines likely contributed to the move.",
                "supporting_evidence": evidence,
                "confidence": "medium",
            }
        )
    out.sort(key=lambda row: row["window_end"] or "", reverse=True)
    return out[:limit]


def _extract_json_object(raw_text):
    text = str(raw_text or "").strip()
    if not text:
        return None

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None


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


def _response_format(schema_name, schema):
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema_name,
            "strict": True,
            "schema": schema,
        },
    }


def _run_structured_llm(*, system_prompt, user_prompt, schema_name, schema):
    started = time.monotonic()
    result = openai_chat_completion(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        response_format=_response_format(schema_name, schema),
    )
    latency_ms = int((time.monotonic() - started) * 1000)
    parsed = _extract_json_object(result["answer"])
    if not isinstance(parsed, dict):
        raise OpenAIChatError("Structured company analysis response was not valid JSON object.")
    return {
        "raw_response": result["answer"],
        "parsed_payload": parsed,
        "model": result.get("model") or "",
        "latency_ms": latency_ms,
    }


def _summary_cutoff_fallback(context):
    return _parse_date((context.get("source_window") or {}).get("end")) or timezone.now().date()


def _build_deterministic_initial_payload(company, context):
    stock_snapshot = context.get("stock_snapshot", {})
    latest_price = stock_snapshot.get("latest_price") or "n/a"
    one_month = (stock_snapshot.get("performance") or {}).get("1m")
    three_month = (stock_snapshot.get("performance") or {}).get("3m")
    valuation = stock_snapshot.get("valuation") or {}
    risk = stock_snapshot.get("risk") or {}
    cutoff_date = _summary_cutoff_fallback(context)

    recent_company_events = (context.get("company_events") or [])[:6]
    recent_macro_events = (context.get("macro_events") or [])[:4]
    causal_analysis = (context.get("causal_windows") or [])[:INITIAL_CAUSAL_WINDOW_LIMIT]

    positive = False
    negative = False
    for value in (one_month, three_month):
        try:
            numeric = float(value)
        except Exception:
            continue
        positive = positive or numeric > 0
        negative = negative or numeric < 0

    if positive and not negative:
        state = CompanyAnalysisSummary.THESIS_STRENGTHENING
    elif negative and not positive:
        state = CompanyAnalysisSummary.THESIS_WEAKENING
    elif positive and negative:
        state = CompanyAnalysisSummary.THESIS_MIXED
    else:
        state = CompanyAnalysisSummary.THESIS_STABLE

    return {
        "baseline_memo": {
            "company_overview": (
                f"{company.name} ({company.ticker}) operates in {company.sector} and is listed on {company.market} "
                f"with primary market exposure to {company.country}."
            ),
            "business_model": (
                f"Business model details are inferred from available structured fields only. "
                f"The company is treated as a {company.sector} name with revenue and valuation sensitivity to sector cycles."
            ),
            "what_usually_moves_the_stock": [
                "Quarterly filings and report updates",
                "Company-specific headlines and strategic announcements",
                "Insider transaction disclosures",
                "Sector and broader market risk sentiment",
            ],
            "key_risk_reward_drivers": _as_list_of_text(
                [
                    f"Forward P/E: {valuation.get('forward_pe') if valuation.get('forward_pe') is not None else 'n/a'}",
                    f"Trailing P/E: {valuation.get('trailing_pe') if valuation.get('trailing_pe') is not None else 'n/a'}",
                    f"Beta/risk profile: {risk.get('summary') or 'n/a'}",
                    f"1M performance: {one_month if one_month is not None else 'n/a'}",
                    f"3M performance: {three_month if three_month is not None else 'n/a'}",
                ],
                max_items=5,
            ),
            "sector_sensitivity": (
                f"Primary sensitivity is to {company.sector} sector developments, valuation multiple shifts, "
                "and broad market liquidity/risk appetite."
            ),
            "cutoff_date": cutoff_date.isoformat(),
        },
        "recent_company_events": recent_company_events,
        "recent_macro_events": recent_macro_events,
        "causal_analysis": causal_analysis,
        "rolling_thesis": {
            "summary": (
                f"Current thesis uses latest price {latest_price}, momentum (1M {one_month}, 3M {three_month}), "
                "and most recent company/macro evidence from stored sources."
            ),
            "state": state,
            "new_catalysts": _as_list_of_text([row.get("title") for row in recent_company_events], max_items=3),
            "new_risks": _as_list_of_text([row.get("title") for row in recent_macro_events], max_items=3),
            "most_relevant_evidence": _as_list_of_text(
                [row.get("title") for row in (recent_company_events + recent_macro_events)],
                max_items=5,
            ),
            "cutoff_date": cutoff_date.isoformat(),
        },
    }


def _normalize_initial_payload(payload, context):
    baseline = payload.get("baseline_memo") if isinstance(payload.get("baseline_memo"), dict) else {}
    rolling = payload.get("rolling_thesis") if isinstance(payload.get("rolling_thesis"), dict) else {}
    cutoff_fallback = _summary_cutoff_fallback(context)

    baseline_cutoff = _parse_date(baseline.get("cutoff_date")) or cutoff_fallback
    rolling_cutoff = _parse_date(rolling.get("cutoff_date")) or baseline_cutoff

    return {
        "baseline_company_overview": _clean_text(baseline.get("company_overview"), max_len=1200),
        "baseline_business_model": _clean_text(baseline.get("business_model"), max_len=1200),
        "baseline_what_moves_stock": _as_list_of_text(baseline.get("what_usually_moves_the_stock"), max_items=8),
        "baseline_key_risk_reward_drivers": _as_list_of_text(baseline.get("key_risk_reward_drivers"), max_items=8),
        "baseline_sector_sensitivity": _clean_text(baseline.get("sector_sensitivity"), max_len=900),
        "baseline_cutoff_date": baseline_cutoff,
        "rolling_thesis_summary": _clean_text(rolling.get("summary"), max_len=1600),
        "rolling_thesis_state": _normalize_thesis_state(rolling.get("state")),
        "rolling_cutoff_date": rolling_cutoff,
        "latest_material_company_events": _normalize_event_rows(
            payload.get("recent_company_events"), max_items=10
        ),
        "latest_material_macro_events": _normalize_event_rows(
            payload.get("recent_macro_events"), max_items=8
        ),
        "latest_causal_analysis": _normalize_causal_rows(
            payload.get("causal_analysis"), max_items=8
        ),
        "rolling_new_catalysts": _as_list_of_text(rolling.get("new_catalysts"), max_items=5),
        "rolling_new_risks": _as_list_of_text(rolling.get("new_risks"), max_items=5),
        "rolling_most_relevant_evidence": _as_list_of_text(rolling.get("most_relevant_evidence"), max_items=6),
    }


def _normalize_incremental_payload(payload, summary, context):
    rolling = payload.get("rolling_thesis") if isinstance(payload.get("rolling_thesis"), dict) else {}
    previous_cutoff = _parse_date(payload.get("previous_cutoff_date")) or summary.rolling_cutoff_date or summary.baseline_cutoff_date
    new_cutoff = _parse_date(payload.get("new_cutoff_date")) or _summary_cutoff_fallback(context)

    evidence_rows = rolling.get("most_relevant_evidence") if isinstance(rolling.get("most_relevant_evidence"), list) else []
    normalized_evidence = []
    for row in evidence_rows[:6]:
        if not isinstance(row, dict):
            continue
        normalized_evidence.append(
            {
                "date": _iso_date(row.get("date")),
                "title": _clean_text(row.get("title"), max_len=220),
                "type": _normalize_event_type(row.get("type")),
                "why_it_matters": _clean_text(row.get("why_it_matters"), max_len=280),
                "direction": _normalize_direction(row.get("direction")),
                "horizon_relevance_5_20d": _normalize_horizon_relevance(row.get("horizon_relevance_5_20d")),
            }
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


def _window_bounds(*event_lists):
    min_date = None
    max_date = None
    for events in event_lists:
        rows = events if isinstance(events, list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in ("date", "window_start", "window_end"):
                parsed = _parse_date(row.get(key))
                if not parsed:
                    continue
                if min_date is None or parsed < min_date:
                    min_date = parsed
                if max_date is None or parsed > max_date:
                    max_date = parsed
    return min_date, max_date


def get_company_analysis_context(company, target_currency, since_date=None):
    """Gather structured company evidence for baseline or incremental analysis generation."""
    normalized_since = _parse_date(since_date)
    is_incremental = normalized_since is not None
    stock_context = build_stock_ai_context(company, target_currency)

    if is_incremental:
        news_limit = INCREMENTAL_COMPANY_NEWS_LIMIT
        reports_limit = INCREMENTAL_REPORTS_LIMIT
        insider_limit = INCREMENTAL_INSIDER_CLUSTER_LIMIT
        macro_limit = INCREMENTAL_MACRO_LIMIT
        causal_limit = INCREMENTAL_CAUSAL_WINDOW_LIMIT
    else:
        news_limit = INITIAL_COMPANY_NEWS_LIMIT
        reports_limit = INITIAL_REPORTS_LIMIT
        insider_limit = INITIAL_INSIDER_CLUSTER_LIMIT
        macro_limit = INITIAL_MACRO_LIMIT
        causal_limit = INITIAL_CAUSAL_WINDOW_LIMIT

    company_news_queryset = CompanyIntelligenceItem.objects.filter(
        company=company,
        category=CompanyIntelligenceItem.CATEGORY_NEWS,
    )
    reports_queryset = CompanyIntelligenceItem.objects.filter(
        company=company,
        category=CompanyIntelligenceItem.CATEGORY_REPORTS,
    )
    insider_queryset = CompanyIntelligenceItem.objects.filter(
        company=company,
        category=CompanyIntelligenceItem.CATEGORY_INSIDER,
    )
    if is_incremental:
        company_news_queryset = company_news_queryset.filter(item_date__gt=normalized_since)
        reports_queryset = reports_queryset.filter(item_date__gt=normalized_since)
        insider_queryset = insider_queryset.filter(item_date__gt=normalized_since)

    company_news_rows = list(company_news_queryset.order_by("-item_date", "-id")[:news_limit])
    report_rows = list(reports_queryset.order_by("-item_date", "-id")[:reports_limit])
    insider_rows = list(insider_queryset.order_by("-item_date", "-id")[:MAX_CANDIDATE_INSIDER_ROWS])

    company_events = []
    company_events.extend(
        [_serialize_company_intelligence(row, event_type="news") for row in company_news_rows]
    )
    company_events.extend(
        [_serialize_company_intelligence(row, event_type="filing") for row in report_rows]
    )

    insider_clusters = _build_insider_trade_clusters(
        insider_rows,
        max_clusters=insider_limit,
    )
    company_events.extend(insider_clusters)
    company_events.sort(key=lambda row: (row.get("date") or "", row.get("title") or ""), reverse=True)

    company_keywords = _company_keyword_set(company)
    macro_queryset = GlobalIntelligenceItem.objects.all()
    if is_incremental:
        macro_queryset = macro_queryset.filter(item_date__gt=normalized_since)
    global_rows = list(macro_queryset.order_by("-item_date", "-id")[:MAX_CANDIDATE_GLOBAL_ROWS])
    macro_events = []
    for row in global_rows:
        if not _is_global_event_relevant(row, company_keywords):
            continue
        macro_events.append(_serialize_global_intelligence(row))
        if len(macro_events) >= macro_limit:
            break

    causal_windows = _build_price_move_windows(
        company,
        since_date=normalized_since,
        limit=causal_limit,
        company_events=company_events,
        macro_events=macro_events,
    )

    window_start, window_end = _window_bounds(company_events, macro_events, causal_windows)
    if window_end is None:
        window_end = timezone.now().date()
    if window_start is None:
        window_start = normalized_since + timedelta(days=1) if normalized_since else window_end

    has_new_evidence = bool(company_events or macro_events or causal_windows)
    return {
        "generated_at": timezone.now().isoformat(),
        "mode": "incremental" if is_incremental else "initial",
        "company": {
            "id": company.id,
            "ticker": company.ticker,
            "name": company.name,
            "sector": company.sector,
            "market": company.market,
            "country": company.country,
            "website": company.website,
        },
        "target_currency": target_currency,
        "since_date": _iso_date(normalized_since),
        "source_window": {
            "start": _iso_date(window_start),
            "end": _iso_date(window_end),
        },
        "stock_snapshot": {
            "latest_price": stock_context.get("latest_price"),
            "performance": stock_context.get("performance", {}),
            "valuation": stock_context.get("valuation", {}),
            "risk": stock_context.get("risk", {}),
            "summary": stock_context.get("summary", ""),
        },
        "company_events": company_events,
        "macro_events": macro_events,
        "causal_windows": causal_windows,
        "has_new_evidence": has_new_evidence,
    }


def _build_initial_analysis_prompt(context):
    return (
        "Build a high-signal baseline memo and initial rolling thesis for this stock.\n"
        "Use only provided context, keep concise, and avoid speculation without evidence.\n"
        "For each event row, provide direction as positive/negative/mixed/neutral whenever possible.\n"
        "Use uncertain only when evidence is genuinely ambiguous.\n"
        "For each event row, include horizon_relevance_5_20d as high/medium/low/uncertain.\n"
        "Output valid JSON matching schema exactly.\n\n"
        f"Context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )


def _build_incremental_analysis_prompt(summary_payload, context):
    return (
        "Update only rolling thesis using post-cutoff evidence.\n"
        "Do not restate old baseline details unless required for causal continuity.\n"
        "For each event row, provide direction as positive/negative/mixed/neutral whenever possible.\n"
        "Use uncertain only when evidence is genuinely ambiguous.\n"
        "For each event row, include horizon_relevance_5_20d as high/medium/low/uncertain.\n"
        "Output valid JSON matching schema exactly.\n\n"
        f"Existing summary JSON:\n{json.dumps(summary_payload, ensure_ascii=False)}\n\n"
        f"Post-cutoff context JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )


def _system_prompt():
    return (
        "You are a stock-analysis memory engine for a paper-portfolio product.\n"
        "Rules:\n"
        "1) Use only provided context.\n"
        "2) Be explicit with exact dates.\n"
        "3) Keep output compact, evidence-grounded, and machine-readable.\n"
        "4) Label event direction clearly (positive/negative/mixed/neutral) whenever possible.\n"
        "5) Add 5-20 day horizon relevance tags (high/medium/low/uncertain) for events.\n"
        "6) Do not produce investment advice.\n"
        "7) Return JSON only."
    )


def _baseline_snapshot_from_summary(summary):
    return {
        "baseline_generated_at": summary.baseline_generated_at.isoformat() if summary.baseline_generated_at else None,
        "baseline_cutoff_date": _iso_date(summary.baseline_cutoff_date),
        "baseline_company_overview": summary.baseline_company_overview,
        "baseline_business_model": summary.baseline_business_model,
        "baseline_what_moves_stock": summary.baseline_what_moves_stock,
        "baseline_key_risk_reward_drivers": summary.baseline_key_risk_reward_drivers,
        "baseline_sector_sensitivity": summary.baseline_sector_sensitivity,
    }


def _rolling_snapshot_from_summary(summary):
    return {
        "rolling_generated_at": summary.rolling_generated_at.isoformat() if summary.rolling_generated_at else None,
        "rolling_cutoff_date": _iso_date(summary.rolling_cutoff_date),
        "rolling_thesis_summary": summary.rolling_thesis_summary,
        "rolling_thesis_state": summary.rolling_thesis_state,
        "latest_material_company_events": summary.latest_material_company_events,
        "latest_material_macro_events": summary.latest_material_macro_events,
        "latest_causal_analysis": summary.latest_causal_analysis,
    }


def _create_version_row(
    *,
    summary,
    version_kind,
    cutoff_start_date,
    cutoff_end_date,
    evidence_snapshot,
    parsed_payload,
    raw_llm_response,
    model_name,
    latency_ms,
):
    CompanyAnalysisSummaryVersion.objects.create(
        summary=summary,
        version_number=summary.summary_version,
        version_kind=version_kind,
        cutoff_start_date=cutoff_start_date,
        cutoff_end_date=cutoff_end_date,
        baseline_snapshot=_baseline_snapshot_from_summary(summary),
        rolling_snapshot=_rolling_snapshot_from_summary(summary),
        evidence_snapshot=evidence_snapshot,
        raw_llm_response=raw_llm_response or "",
        parsed_payload=parsed_payload or {},
        model_name=model_name or "",
        latency_ms=latency_ms,
    )


def serialize_company_analysis_summary(summary):
    """Serialize a compact company-analysis memory payload for prediction context."""
    return {
        "ticker": summary.company.ticker,
        "summary_version": summary.summary_version,
        "baseline": {
            "generated_at": summary.baseline_generated_at.isoformat() if summary.baseline_generated_at else None,
            "cutoff_date": _iso_date(summary.baseline_cutoff_date),
            "company_overview": summary.baseline_company_overview,
            "business_model": summary.baseline_business_model,
            "what_usually_moves_the_stock": summary.baseline_what_moves_stock,
            "key_risk_reward_drivers": summary.baseline_key_risk_reward_drivers,
            "sector_sensitivity": summary.baseline_sector_sensitivity,
        },
        "rolling": {
            "generated_at": summary.rolling_generated_at.isoformat() if summary.rolling_generated_at else None,
            "cutoff_date": _iso_date(summary.rolling_cutoff_date),
            "thesis_summary": summary.rolling_thesis_summary,
            "thesis_state": summary.rolling_thesis_state,
            "latest_material_company_events": summary.latest_material_company_events,
            "latest_material_macro_events": summary.latest_material_macro_events,
            "latest_causal_analysis": summary.latest_causal_analysis,
        },
        "source_window": {
            "start": _iso_date(summary.source_window_start),
            "end": _iso_date(summary.source_window_end),
        },
        "model_name": summary.model_name,
        "updated_at": summary.updated_at.isoformat() if summary.updated_at else None,
    }


def build_initial_company_analysis(company, target_currency, *, force_rebuild=False):
    """Create or rebuild baseline memo + rolling thesis for a company analysis summary."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    context = get_company_analysis_context(company, target_currency, since_date=None)

    llm_failure = None
    try:
        llm_result = _run_structured_llm(
            system_prompt=_system_prompt(),
            user_prompt=_build_initial_analysis_prompt(context),
            schema_name="company_analysis_initial",
            schema=INITIAL_ANALYSIS_SCHEMA,
        )
        normalized = _normalize_initial_payload(llm_result["parsed_payload"], context)
        raw_response = llm_result["raw_response"]
        parsed_payload = llm_result["parsed_payload"]
        model_name = llm_result["model"]
        latency_ms = llm_result["latency_ms"]
    except Exception as exc:
        llm_failure = exc
        logger.warning("Initial company analysis LLM unavailable for %s: %s", company.ticker, exc)
        deterministic = _build_deterministic_initial_payload(company, context)
        normalized = _normalize_initial_payload(deterministic, context)
        raw_response = ""
        parsed_payload = deterministic
        model_name = DEFAULT_FALLBACK_MODEL_NAME
        latency_ms = None

    now = timezone.now()
    version_kind = (
        CompanyAnalysisSummaryVersion.KIND_FULL_REBUILD
        if summary and force_rebuild
        else CompanyAnalysisSummaryVersion.KIND_INITIAL_BASELINE
    )
    with transaction.atomic():
        if summary is None:
            summary = CompanyAnalysisSummary.objects.create(company=company)

        summary.baseline_generated_at = now
        summary.baseline_cutoff_date = normalized["baseline_cutoff_date"]
        summary.baseline_company_overview = normalized["baseline_company_overview"]
        summary.baseline_business_model = normalized["baseline_business_model"]
        summary.baseline_what_moves_stock = normalized["baseline_what_moves_stock"]
        summary.baseline_key_risk_reward_drivers = normalized["baseline_key_risk_reward_drivers"]
        summary.baseline_sector_sensitivity = normalized["baseline_sector_sensitivity"]
        summary.rolling_generated_at = now
        summary.rolling_cutoff_date = normalized["rolling_cutoff_date"]
        summary.rolling_thesis_summary = normalized["rolling_thesis_summary"]
        summary.rolling_thesis_state = normalized["rolling_thesis_state"]
        summary.latest_material_company_events = normalized["latest_material_company_events"]
        summary.latest_material_macro_events = normalized["latest_material_macro_events"]
        summary.latest_causal_analysis = normalized["latest_causal_analysis"]
        summary.source_window_start = _parse_date((context.get("source_window") or {}).get("start"))
        summary.source_window_end = _parse_date((context.get("source_window") or {}).get("end"))
        summary.model_name = model_name or ""
        summary.last_raw_response_hash = _sha256(raw_response)
        summary.summary_version = (summary.summary_version or 0) + 1
        summary.save()

        _create_version_row(
            summary=summary,
            version_kind=version_kind,
            cutoff_start_date=summary.source_window_start,
            cutoff_end_date=summary.rolling_cutoff_date or summary.source_window_end,
            evidence_snapshot=context,
            parsed_payload=parsed_payload,
            raw_llm_response=raw_response,
            model_name=model_name,
            latency_ms=latency_ms,
        )

    if llm_failure and not summary.baseline_company_overview:
        raise OpenAIChatError(str(llm_failure)) from llm_failure
    return summary


def update_company_analysis_since_cutoff(company, target_currency):
    """Incrementally refresh rolling thesis using only evidence after saved cutoff date."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    if summary is None:
        return build_initial_company_analysis(company, target_currency)

    previous_cutoff = summary.rolling_cutoff_date or summary.baseline_cutoff_date
    context = get_company_analysis_context(company, target_currency, since_date=previous_cutoff)
    if not context.get("has_new_evidence"):
        return summary

    try:
        llm_result = _run_structured_llm(
            system_prompt=_system_prompt(),
            user_prompt=_build_incremental_analysis_prompt(
                serialize_company_analysis_summary(summary),
                context,
            ),
            schema_name="company_analysis_incremental",
            schema=INCREMENTAL_ANALYSIS_SCHEMA,
        )
        parsed_payload = llm_result["parsed_payload"]
        raw_response = llm_result["raw_response"]
        model_name = llm_result["model"]
        latency_ms = llm_result["latency_ms"]
    except Exception as exc:
        logger.warning(
            "Incremental company analysis LLM unavailable for %s; preserving existing summary: %s",
            company.ticker,
            exc,
        )
        return summary

    normalized = _normalize_incremental_payload(parsed_payload, summary, context)

    merged_company_events = (context.get("company_events") or [])[:8]
    merged_macro_events = (context.get("macro_events") or [])[:6]
    merged_causal = (summary.latest_causal_analysis or []) + normalized["causal_analysis_additions"]
    merged_causal = _normalize_causal_rows(merged_causal, max_items=10)

    with transaction.atomic():
        summary.rolling_generated_at = timezone.now()
        summary.rolling_cutoff_date = normalized["rolling_cutoff_date"] or summary.rolling_cutoff_date
        summary.rolling_thesis_summary = normalized["rolling_thesis_summary"] or summary.rolling_thesis_summary
        summary.rolling_thesis_state = normalized["rolling_thesis_state"] or summary.rolling_thesis_state
        summary.latest_material_company_events = merged_company_events
        summary.latest_material_macro_events = merged_macro_events
        summary.latest_causal_analysis = merged_causal
        summary.source_window_start = _parse_date((context.get("source_window") or {}).get("start")) or summary.source_window_start
        summary.source_window_end = _parse_date((context.get("source_window") or {}).get("end")) or summary.source_window_end
        summary.model_name = model_name or summary.model_name
        summary.last_raw_response_hash = _sha256(raw_response) or summary.last_raw_response_hash
        summary.summary_version = (summary.summary_version or 0) + 1
        summary.save()

        _create_version_row(
            summary=summary,
            version_kind=CompanyAnalysisSummaryVersion.KIND_INCREMENTAL_UPDATE,
            cutoff_start_date=normalized["previous_cutoff_date"] or previous_cutoff,
            cutoff_end_date=summary.rolling_cutoff_date or summary.source_window_end,
            evidence_snapshot=context,
            parsed_payload=parsed_payload,
            raw_llm_response=raw_response,
            model_name=model_name,
            latency_ms=latency_ms,
        )

    return summary


def ensure_company_analysis_summary(company, target_currency, force_rebuild=False):
    """Return up-to-date company analysis summary, creating/rebuilding only when needed."""
    summary = CompanyAnalysisSummary.objects.filter(company=company).first()
    if summary is None:
        return build_initial_company_analysis(company, target_currency)
    if force_rebuild:
        return build_initial_company_analysis(company, target_currency, force_rebuild=True)
    return update_company_analysis_since_cutoff(company, target_currency)
