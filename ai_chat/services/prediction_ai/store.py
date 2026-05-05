from decimal import Decimal

from django.utils import timezone

from ai_chat.models import UserStockDecisionContext
from news.models import CompanyIntelligenceItem, GlobalIntelligenceItem
from stocks.services.ai_context import build_stock_ai_context

MAX_COMPANY_NEWS_ITEMS = 3
MAX_INSIDER_ITEMS = 3
MAX_GLOBAL_NEWS_ITEMS = 3
MAX_SUPPORTING_NEWS_ITEMS = 8
POSITIVE_EVENT_TOKENS = (
    "beat",
    "growth",
    "raise",
    "upgrade",
    "launch",
    "partnership",
    "approval",
    "record",
    "buyback",
    "expands",
    "acquisition",
    "fÃ¶rvÃ¤rv",
    "kÃ¶p",
)
NEGATIVE_EVENT_TOKENS = (
    "miss",
    "decline",
    "downgrade",
    "warning",
    "cut",
    "lawsuit",
    "investigation",
    "recall",
    "delay",
    "profit warning",
    "supply disruption",
    "sell-off",
    "avyttring",
    "sÃ¤lj",
)

STATE_TO_SCORE_ADJUSTMENT = {
    UserStockDecisionContext.THESIS_IMPROVING: Decimal("0.35"),
    UserStockDecisionContext.THESIS_STABLE: Decimal("0.12"),
    UserStockDecisionContext.THESIS_WEAKENING: Decimal("-0.35"),
    UserStockDecisionContext.THESIS_UNCERTAIN: Decimal("0.00"),
}

DECISION_TO_SCORE_ADJUSTMENT = {
    UserStockDecisionContext.DECISION_BUY: Decimal("0.10"),
    UserStockDecisionContext.DECISION_HOLD: Decimal("0.05"),
    UserStockDecisionContext.DECISION_WATCH: Decimal("0.00"),
    UserStockDecisionContext.DECISION_TRIM: Decimal("-0.10"),
    UserStockDecisionContext.DECISION_SELL: Decimal("-0.20"),
    UserStockDecisionContext.DECISION_NONE: Decimal("0.00"),
}


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _truncate(value, max_length=460):
    text = (value or "").strip()
    if len(text) <= max_length:
        return text
    return text[: max_length - 3].rstrip() + "..."


def _latest_company_rows(company, category, limit):
    return list(
        CompanyIntelligenceItem.objects.filter(company=company, category=category)
        .order_by("-item_date", "-id")[:limit]
    )


def _latest_global_rows(limit):
    return list(GlobalIntelligenceItem.objects.order_by("-item_date", "-id")[:limit])


def _serialize_company_row(row):
    return {
        "title": row.title,
        "url": row.url,
        "source": row.source,
        "date": row.item_date.isoformat() if row.item_date else None,
        "summary": row.ai_summary,
        "why_it_matters": row.ai_why_it_matters,
        "direction": row.ai_direction,
        "horizon_relevance_5_20d": row.ai_horizon_relevance,
    }


def _serialize_global_row(row):
    return {
        "title": row.title,
        "url": row.url,
        "source": row.source,
        "category": row.category,
        "date": row.item_date.isoformat() if row.item_date else None,
        "summary": row.summary,
        "impact_summary": row.impact_summary,
    }


def _build_company_news_summary(news_rows):
    if not news_rows:
        return "No recent company-specific news in stored history."
    lines = []
    for row in news_rows:
        date_label = row.item_date.isoformat() if row.item_date else "unknown date"
        summary = row.ai_summary or row.ai_why_it_matters or row.title
        lines.append(f"{date_label}: {summary}")
    return _truncate(" | ".join(lines))


def _build_report_summary(report_rows):
    if not report_rows:
        return "No recent report/filing summary available."
    latest = report_rows[0]
    date_label = latest.item_date.isoformat() if latest.item_date else "unknown date"
    report = latest.report_summary if isinstance(latest.report_summary, dict) else {}
    summary = latest.ai_summary or report.get("summary") or latest.title
    return _truncate(f"Latest report ({date_label}) from {latest.source or 'source'}: {summary}")


def _build_insider_summary(insider_rows):
    if not insider_rows:
        return "No recent insider trade disclosures in stored history."
    lines = []
    for row in insider_rows:
        date_label = row.item_date.isoformat() if row.item_date else "unknown date"
        summary = row.ai_summary or row.ai_why_it_matters or row.title
        lines.append(f"{date_label}: {summary}")
    return _truncate(" | ".join(lines), max_length=820)


def _build_global_news_summaries(global_rows):
    output = []
    for row in global_rows:
        output.append(_serialize_global_row(row))
    return output


def _row_signal_bias(rows):
    score = 0
    for row in rows:
        title = (getattr(row, "title", "") or "").lower()
        if not title:
            continue
        positive_hits = sum(token in title for token in POSITIVE_EVENT_TOKENS)
        negative_hits = sum(token in title for token in NEGATIVE_EVENT_TOKENS)
        if positive_hits and not negative_hits:
            score += 1
        elif negative_hits and not positive_hits:
            score -= 1
    return score


def _derive_thesis_state(stock_context, *, company_news_rows=None, report_rows=None, insider_rows=None):
    performance = stock_context.get("performance", {}) if isinstance(stock_context, dict) else {}
    valuation = stock_context.get("valuation", {}) if isinstance(stock_context, dict) else {}
    one_month = _to_decimal(performance.get("1m"))
    three_month = _to_decimal(performance.get("3m"))
    forward_pe = _to_decimal(valuation.get("forward_pe"))

    positive_momentum = (
        (one_month is not None and one_month > 0)
        or (three_month is not None and three_month > 0)
    )
    negative_momentum = (
        (one_month is not None and one_month < 0)
        or (three_month is not None and three_month < 0)
    )
    evidence_bias = (
        _row_signal_bias(company_news_rows or [])
        + _row_signal_bias(report_rows or [])
        + _row_signal_bias(insider_rows or [])
    )

    if evidence_bias >= 2 and not negative_momentum:
        return UserStockDecisionContext.THESIS_IMPROVING
    if evidence_bias <= -2 and not positive_momentum:
        return UserStockDecisionContext.THESIS_WEAKENING
    if positive_momentum and (forward_pe is None or forward_pe <= Decimal("24")):
        return UserStockDecisionContext.THESIS_IMPROVING
    if negative_momentum and forward_pe is not None and forward_pe > Decimal("32"):
        return UserStockDecisionContext.THESIS_WEAKENING
    if one_month is None and three_month is None and forward_pe is None:
        return UserStockDecisionContext.THESIS_UNCERTAIN
    return UserStockDecisionContext.THESIS_STABLE


def _build_baseline_thesis(company, stock_context, company_news_summary, report_summary, insider_summary, global_rows):
    company_data = stock_context.get("company", {}) if isinstance(stock_context, dict) else {}
    valuation = stock_context.get("valuation", {}) if isinstance(stock_context, dict) else {}
    performance = stock_context.get("performance", {}) if isinstance(stock_context, dict) else {}
    summary = stock_context.get("summary") or ""

    latest_global = global_rows[0] if global_rows else None
    global_note = (
        f"Global context: {latest_global.impact_summary or latest_global.title}."
        if latest_global
        else "Global context: no stored global signal yet."
    )
    return _truncate(
        (
            f"Baseline thesis for {company_data.get('ticker') or company.ticker}: {summary} "
            f"Sector {company_data.get('sector') or company.sector}. "
            f"1M {performance.get('1m') or 'n/a'}%, 3M {performance.get('3m') or 'n/a'}%, "
            f"forward P/E {valuation.get('forward_pe') if valuation.get('forward_pe') is not None else 'n/a'}. "
            f"Company news: {company_news_summary}. "
            f"Report context: {report_summary}. "
            f"Insider context: {insider_summary}. "
            f"{global_note}"
        ),
        max_length=1200,
    )


def _build_evolution_summary(previous_summary, thesis_state, decision_type, decision_reason):
    if not previous_summary:
        return _truncate(
            f"Initial thesis state: {thesis_state}. Current decision bias: {decision_type or UserStockDecisionContext.DECISION_WATCH}. "
            f"Reason: {decision_reason or 'No explicit decision reason captured yet.'}",
            max_length=1200,
        )
    return _truncate(
        (
            f"{previous_summary} | Latest update: thesis is {thesis_state}; "
            f"decision is {decision_type or UserStockDecisionContext.DECISION_WATCH}; "
            f"reason: {decision_reason or 'not updated'}"
        ),
        max_length=1200,
    )


def _score_adjustment(thesis_state, decision_type):
    return (
        STATE_TO_SCORE_ADJUSTMENT.get(thesis_state, Decimal("0.00"))
        + DECISION_TO_SCORE_ADJUSTMENT.get(decision_type or UserStockDecisionContext.DECISION_NONE, Decimal("0.00"))
    ).quantize(Decimal("0.01"))


def _extract_action_tickers(action_text, available_tickers):
    text = (action_text or "").upper()
    return [ticker for ticker in available_tickers if ticker and ticker.upper() in text]


def _map_action_type_to_decision(action_type):
    normalized = (action_type or "").strip().lower().replace(" ", "_")
    if normalized in {UserStockDecisionContext.DECISION_BUY, "partial_buy"}:
        return UserStockDecisionContext.DECISION_BUY
    if normalized in {UserStockDecisionContext.DECISION_SELL, "partial_sell"}:
        return UserStockDecisionContext.DECISION_SELL
    if normalized in {UserStockDecisionContext.DECISION_TRIM, "rebalance"}:
        return UserStockDecisionContext.DECISION_TRIM
    if normalized in {UserStockDecisionContext.DECISION_HOLD, "keep_cash"}:
        return UserStockDecisionContext.DECISION_HOLD
    if normalized in {"sell_and_buy"}:
        return UserStockDecisionContext.DECISION_TRIM
    if normalized in {UserStockDecisionContext.DECISION_WATCH, UserStockDecisionContext.DECISION_NONE}:
        return normalized
    return UserStockDecisionContext.DECISION_WATCH


def ensure_stock_memory_for_company(user, company, target_currency, *, fast_mode=False):
    """Ensure a baseline decision-memory record exists and is refreshed for one user+stock."""
    context, _created = UserStockDecisionContext.objects.get_or_create(
        user=user,
        company=company,
    )

    stock_context = build_stock_ai_context(company, target_currency, fast_mode=fast_mode)
    company_news_rows = _latest_company_rows(company, CompanyIntelligenceItem.CATEGORY_NEWS, MAX_COMPANY_NEWS_ITEMS)
    insider_rows = _latest_company_rows(company, CompanyIntelligenceItem.CATEGORY_INSIDER, MAX_INSIDER_ITEMS)
    report_rows = _latest_company_rows(company, CompanyIntelligenceItem.CATEGORY_REPORTS, 1)
    global_rows = _latest_global_rows(MAX_GLOBAL_NEWS_ITEMS)

    company_news_summary = _build_company_news_summary(company_news_rows)
    insider_summary = _build_insider_summary(insider_rows)
    report_summary = _build_report_summary(report_rows)
    thesis_state = _derive_thesis_state(
        stock_context,
        company_news_rows=company_news_rows,
        report_rows=report_rows,
        insider_rows=insider_rows,
    )
    latest_summary = _truncate(stock_context.get("summary") or "")

    if not context.is_baseline_ready:
        context.baseline_thesis = _build_baseline_thesis(
            company=company,
            stock_context=stock_context,
            company_news_summary=company_news_summary,
            report_summary=report_summary,
            insider_summary=insider_summary,
            global_rows=global_rows,
        )
        context.is_baseline_ready = True
        context.baseline_generated_at = timezone.now()

    context.latest_ai_summary = latest_summary
    context.latest_company_news_summary = company_news_summary
    context.latest_insider_trades_summaries = [_serialize_company_row(row) for row in insider_rows]
    context.latest_report_summary = report_summary
    context.latest_global_news_summaries = _build_global_news_summaries(global_rows)
    context.thesis_state = thesis_state
    context.context_score_adjustment = _score_adjustment(thesis_state, context.last_decision_type)
    context.thesis_evolution_summary = _build_evolution_summary(
        context.thesis_evolution_summary,
        thesis_state=thesis_state,
        decision_type=context.last_decision_type,
        decision_reason=context.last_decision_reason,
    )
    context.last_context_refresh_at = timezone.now()
    context.save()
    return context


def ensure_stock_memory_for_watchlist(user, companies, target_currency, *, fast_mode=False):
    """Ensure per-user stock memory for each watchlist company.

    Returns a ticker-keyed serialized memory payload used by prediction context
    builders. `fast_mode=True` keeps this suitable for prediction hot paths.
    """
    memories = {}
    for company in companies:
        memory = ensure_stock_memory_for_company(
            user,
            company,
            target_currency,
            fast_mode=fast_mode,
        )
        memories[company.ticker] = serialize_stock_memory(memory)
    return memories


def serialize_stock_memory(memory):
    """Serialize persistent stock memory for AI context payloads."""
    return {
        "ticker": memory.company.ticker,
        "company_id": memory.company_id,
        "baseline_thesis": memory.baseline_thesis,
        "latest_ai_summary": memory.latest_ai_summary,
        "latest_company_news_summary": memory.latest_company_news_summary,
        "latest_insider_trades_summaries": memory.latest_insider_trades_summaries,
        "latest_global_news_summaries": memory.latest_global_news_summaries,
        "latest_decision_supporting_news": memory.latest_decision_supporting_news,
        "latest_report_summary": memory.latest_report_summary,
        "last_decision_type": memory.last_decision_type,
        "last_decision_reason": memory.last_decision_reason,
        "thesis_state": memory.thesis_state,
        "thesis_evolution_summary": memory.thesis_evolution_summary,
        "context_score_adjustment": format(memory.context_score_adjustment, "f"),
        "last_context_refresh_at": memory.last_context_refresh_at.isoformat() if memory.last_context_refresh_at else None,
        "created_at": memory.created_at.isoformat() if memory.created_at else None,
        "updated_at": memory.updated_at.isoformat() if memory.updated_at else None,
    }


def update_stock_memory_from_prediction(
    user,
    companies,
    target_currency,
    plan,
    *,
    existing_memories_by_ticker=None,
):
    """Persist latest per-stock decision state from enforced prediction output.

    This runs after deterministic enforcement so stored memory reflects what was
    actually recommended/executable, not raw pre-validation LLM intent.
    """
    memories_by_ticker = dict(existing_memories_by_ticker or {})
    contexts = {
        ctx.company.ticker: ctx
        for ctx in UserStockDecisionContext.objects.filter(
            user=user,
            company__in=companies,
        ).select_related("company")
    }
    missing_companies = [company for company in companies if company.ticker not in contexts]
    if missing_companies:
        ensured_memories = ensure_stock_memory_for_watchlist(user, missing_companies, target_currency)
        memories_by_ticker.update(ensured_memories)
        contexts = {
            ctx.company.ticker: ctx
            for ctx in UserStockDecisionContext.objects.filter(
                user=user,
                company__in=companies,
            ).select_related("company")
        }

    ranked_actions = ((plan or {}).get("actions") or {}).get("ranked") or []
    recommendation = (plan or {}).get("recommendation") if isinstance((plan or {}).get("recommendation"), dict) else None
    primary = (plan or {}).get("primary_recommendation") if isinstance((plan or {}).get("primary_recommendation"), dict) else None
    alternative = (plan or {}).get("alternative_considered") if isinstance((plan or {}).get("alternative_considered"), dict) else None
    available_tickers = set(contexts.keys())
    action_by_ticker = {}

    prioritized_actions = []
    if recommendation:
        prioritized_actions.append(
            {
                "action_type": recommendation.get("action_type"),
                "motivation": recommendation.get("why_this_is_good") or recommendation.get("motivation"),
                "actions": recommendation.get("actions") or [],
            }
        )
    if primary:
        prioritized_actions.append(
            {
                "action_type": primary.get("action_type"),
                "motivation": primary.get("why_this_is_good"),
                "actions": primary.get("actions") or [],
            }
        )
    if alternative:
        prioritized_actions.append(
            {
                "action_type": alternative.get("action_type"),
                "motivation": alternative.get("why_it_was_considered"),
                "actions": alternative.get("actions") or [],
            }
        )

    for action in prioritized_actions:
        action_type = _map_action_type_to_decision(action.get("action_type"))
        action_reason = _truncate(action.get("motivation") or "", max_length=460)
        action_rows = action.get("actions") if isinstance(action.get("actions"), list) else []
        for action_row in action_rows:
            if not isinstance(action_row, dict):
                continue
            ticker = (action_row.get("ticker") or "").strip().upper()
            if not ticker or ticker not in available_tickers or ticker in action_by_ticker:
                continue
            action_by_ticker[ticker] = {
                "decision_type": action_type,
                "decision_reason": action_reason,
            }

    for action in ranked_actions:
        action_type = _map_action_type_to_decision(action.get("action_type"))
        action_reason = _truncate(action.get("motivation") or "", max_length=460)
        touched = []
        if isinstance(action.get("actions"), list):
            touched = [
                (row.get("ticker") or "").strip().upper()
                for row in action.get("actions")
                if isinstance(row, dict)
            ]
            touched = [ticker for ticker in touched if ticker in available_tickers]
        if not touched:
            touched = _extract_action_tickers(action.get("what"), available_tickers)
        for ticker in touched:
            if ticker in action_by_ticker:
                continue
            action_by_ticker[ticker] = {
                "decision_type": action_type or UserStockDecisionContext.DECISION_WATCH,
                "decision_reason": action_reason,
            }

    global_rows = _latest_global_rows(MAX_SUPPORTING_NEWS_ITEMS)
    global_news_payload = [_serialize_global_row(row) for row in global_rows]

    for company in companies:
        context = contexts.get(company.ticker)
        if not context:
            continue

        decision_payload = action_by_ticker.get(company.ticker)
        if decision_payload:
            context.last_decision_type = decision_payload["decision_type"][:16]
            context.last_decision_reason = decision_payload["decision_reason"]
        elif not context.last_decision_type:
            context.last_decision_type = UserStockDecisionContext.DECISION_WATCH
            context.last_decision_reason = "No explicit action in the latest ranked plan."

        company_news_rows = _latest_company_rows(company, CompanyIntelligenceItem.CATEGORY_NEWS, 2)
        insider_rows = _latest_company_rows(company, CompanyIntelligenceItem.CATEGORY_INSIDER, MAX_INSIDER_ITEMS)
        report_rows = _latest_company_rows(company, CompanyIntelligenceItem.CATEGORY_REPORTS, 1)
        supporting_rows = [_serialize_company_row(row) for row in insider_rows + company_news_rows + report_rows]
        context.latest_insider_trades_summaries = [_serialize_company_row(row) for row in insider_rows]
        context.latest_decision_supporting_news = (supporting_rows + global_news_payload)[:MAX_SUPPORTING_NEWS_ITEMS]
        context.context_score_adjustment = _score_adjustment(context.thesis_state, context.last_decision_type)
        context.thesis_evolution_summary = _build_evolution_summary(
            context.thesis_evolution_summary,
            thesis_state=context.thesis_state,
            decision_type=context.last_decision_type,
            decision_reason=context.last_decision_reason,
        )
        context.last_context_refresh_at = timezone.now()
        context.save(update_fields=[
            "last_decision_type",
            "last_decision_reason",
            "latest_insider_trades_summaries",
            "latest_decision_supporting_news",
            "context_score_adjustment",
            "thesis_evolution_summary",
            "last_context_refresh_at",
            "updated_at",
        ])

        memories_by_ticker[company.ticker] = serialize_stock_memory(context)

    return memories_by_ticker


def store_llm_prediction_result(user, companies, target_currency, *, context, llm_payload, enforced_plan):
    """Persist per-stock memory after the LLM decision is enforced."""
    parsed = llm_payload if isinstance(llm_payload, dict) else {}
    recommendation = parsed.get("recommendation", {}) if isinstance(parsed.get("recommendation"), dict) else {}
    thesis = parsed.get("new_prediction_thesis", {}) if isinstance(parsed.get("new_prediction_thesis"), dict) else {}
    return update_stock_memory_from_prediction(
        user,
        companies,
        target_currency,
        {
            "summary": thesis.get("summary") or recommendation.get("summary", ""),
            "recommendation": {
                **recommendation,
                "action_type": enforced_plan.get("action_type"),
                "actions": enforced_plan.get("actions"),
                "action_summary": enforced_plan.get("action_summary"),
                # User stock memory still expects the old reason field name.
                "why_this_is_good": recommendation.get("why_this_action", ""),
            },
            "actions": {"ranked": []},
        },
        existing_memories_by_ticker=context.get("stock_memory_by_ticker"),
    )

