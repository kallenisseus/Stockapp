"""Evidence gathering and refresh logic for company-analysis memory."""

import logging
import re
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from news.company_intelligence import fetch_company_intelligence
from news.company_intelligence.company_profile import fetch_ticker_profile
from news.models import CompanyIntelligenceItem, GlobalIntelligenceItem
from stocks.models import StoredPriceBar
from stocks.services.ai_context import build_stock_ai_context

from .constants import (
    COMPANY_INTELLIGENCE_REFRESH_LOCK_SECONDS,
    COMPANY_INTELLIGENCE_REFRESH_TTL,
    INITIAL_CAUSAL_WINDOW_LIMIT,
    INITIAL_COMPANY_NEWS_LIMIT,
    INITIAL_INSIDER_CLUSTER_LIMIT,
    INITIAL_MACRO_LIMIT,
    INITIAL_REPORTS_LIMIT,
    INCREMENTAL_CAUSAL_WINDOW_LIMIT,
    INCREMENTAL_COMPANY_NEWS_LIMIT,
    INCREMENTAL_INSIDER_CLUSTER_LIMIT,
    INCREMENTAL_MACRO_LIMIT,
    INCREMENTAL_REPORTS_LIMIT,
    INSIDER_CLUSTER_WINDOW_DAYS,
    MAX_CANDIDATE_GLOBAL_ROWS,
    MAX_CANDIDATE_INSIDER_ROWS,
)
from .normalization import (
    _as_list_of_text,
    _build_event_why_it_matters,
    _clean_text,
    _infer_event_direction,
    _infer_horizon_relevance,
    _iso_date,
    _normalize_direction,
    _parse_date,
)

logger = logging.getLogger(__name__)

def _serialize_company_intelligence(row, *, event_type):
    event_date = row.item_date or (row.first_seen_at.date() if row.first_seen_at else timezone.now().date())
    item_summary = _clean_text(row.ai_summary, max_len=240)
    stored_why_it_matters = _clean_text(row.ai_why_it_matters, max_len=320)
    report_summary = row.report_summary if event_type in {"filing", "report"} else {}
    if stored_why_it_matters:
        why_it_matters = stored_why_it_matters
    elif item_summary:
        why_it_matters = item_summary
    elif isinstance(report_summary, dict) and report_summary:
        summary_line = _clean_text(report_summary.get("summary"), max_len=220)
        why_bullets = _as_list_of_text(report_summary.get("why_it_matters_5_20d"), max_items=2, max_item_len=120)
        red_flags = _as_list_of_text(report_summary.get("red_flags"), max_items=2, max_item_len=120)
        why_it_matters = _clean_text(
            " ".join(part for part in [summary_line, *why_bullets, *red_flags] if part),
            max_len=320,
        )
    else:
        why_it_matters = _build_event_why_it_matters(
            title=row.title,
            event_type=event_type,
            source=row.source,
        )
    return {
        "date": _iso_date(event_date),
        "title": row.title,
        "type": event_type,
        "source": row.source,
        "url": row.url,
        "summary": item_summary,
        "why_it_matters": why_it_matters,
        "direction": row.ai_direction or _infer_event_direction(title=row.title, why_it_matters=why_it_matters),
        "horizon_relevance_5_20d": row.ai_horizon_relevance or _infer_horizon_relevance(
            event_date=event_date,
            title=row.title,
            event_type=event_type,
        ),
    }

def _serialize_global_intelligence(row):
    event_date = row.item_date or (row.first_seen_at.date() if row.first_seen_at else timezone.now().date())
    why_it_matters = _build_event_why_it_matters(
        title=row.impact_summary or row.summary or row.title,
        event_type="macro",
        source=row.source,
    )
    return {
        "date": _iso_date(event_date),
        "title": row.title,
        "type": "macro",
        "source": row.source,
        "url": row.url,
        "why_it_matters": why_it_matters,
        "direction": _infer_event_direction(title=row.title, why_it_matters=why_it_matters),
        "horizon_relevance_5_20d": _infer_horizon_relevance(
            event_date=event_date,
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
        nearby_events = []
        for offset in range(0, 3):
            candidate_date = bar_date - timedelta(days=offset)
            for event in company_events_by_date.get(candidate_date, []):
                if isinstance(event, dict):
                    nearby_events.append(event)
        evidence = _as_list_of_text(
            [row.get("title") for row in nearby_events],
            max_items=3,
            max_item_len=180,
        )

        confidence = "medium"
        if nearby_events:
            directions = {
                _normalize_direction(row.get("direction"))
                for row in nearby_events
                if isinstance(row, dict)
            }
            directions.discard("uncertain")
            if directions == {"positive"}:
                direction_note = "predominantly positive"
                confidence = "high"
            elif directions == {"negative"}:
                direction_note = "predominantly negative"
                confidence = "high"
            elif directions:
                direction_note = "mixed"
            else:
                direction_note = "directionally unclear"
            why_it_likely_happened = _clean_text(
                (
                    f"{len(nearby_events)} nearby headline(s) likely contributed; "
                    f"signals were {direction_note} over the 0-2 day window."
                ),
                max_len=320,
            )
        else:
            why_it_likely_happened = "No clearly matched nearby headline was found; move may reflect broader flow or latent catalysts."
        if not evidence:
            evidence = ["No directly matching same-week headline was found in stored evidence."]

        out.append(
            {
                "window_start": _iso_date(prev_bar["bar_date"]),
                "window_end": _iso_date(bar_date),
                "what_happened": f"Daily close moved {move_pct:.2f}% with intraday range {range_pct:.2f}%.",
                "why_it_likely_happened": why_it_likely_happened,
                "supporting_evidence": evidence,
                "confidence": confidence,
            }
        )
    out.sort(key=lambda row: row["window_end"] or "", reverse=True)
    return out[:limit]

def _backfill_missing_company_item_dates(company):
    rows = list(
        CompanyIntelligenceItem.objects.filter(company=company, item_date__isnull=True).only(
            "id",
            "first_seen_at",
            "item_date",
        )
    )
    if not rows:
        return 0
    today = timezone.now().date()
    for row in rows:
        row.item_date = row.first_seen_at.date() if row.first_seen_at else today
    CompanyIntelligenceItem.objects.bulk_update(rows, ["item_date"], batch_size=500)
    return len(rows)

def _refresh_company_intelligence_if_needed(company):
    queryset = CompanyIntelligenceItem.objects.filter(company=company)
    total_rows = queryset.count()
    dated_rows = queryset.filter(item_date__isnull=False).count()
    latest_check = getattr(company, "last_intelligence_check_at", None)
    is_stale = latest_check is None or (timezone.now() - latest_check) >= COMPANY_INTELLIGENCE_REFRESH_TTL
    needs_refresh = total_rows == 0 or dated_rows == 0 or is_stale
    if not needs_refresh:
        repaired_dates = _backfill_missing_company_item_dates(company)
        return {
            "refreshed": False,
            "reason": "fresh",
            "repaired_dates": repaired_dates,
        }

    lock_key = f"company_intelligence_refresh_lock:{company.pk}"
    if not cache.add(lock_key, True, timeout=COMPANY_INTELLIGENCE_REFRESH_LOCK_SECONDS):
        repaired_dates = _backfill_missing_company_item_dates(company)
        return {
            "refreshed": False,
            "reason": "in_progress",
            "repaired_dates": repaired_dates,
        }

    try:
        force_refresh = total_rows == 0 or dated_rows == 0
        fetch_company_intelligence(company, force=force_refresh)
        repaired_dates = _backfill_missing_company_item_dates(company)
        return {
            "refreshed": True,
            "reason": "updated",
            "repaired_dates": repaired_dates,
        }
    except Exception as exc:
        logger.warning("Company intelligence refresh failed for %s: %s", company.ticker, exc)
        repaired_dates = _backfill_missing_company_item_dates(company)
        return {
            "refreshed": False,
            "reason": "failed",
            "repaired_dates": repaired_dates,
        }
    finally:
        cache.delete(lock_key)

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

def get_company_analysis_context(
    company,
    target_currency,
    since_date=None,
    *,
    refresh_company_intelligence=True,
    allow_profile_network=True,
):
    """Gather structured company evidence for baseline or incremental analysis generation."""
    if refresh_company_intelligence:
        _refresh_company_intelligence_if_needed(company)
    else:
        _backfill_missing_company_item_dates(company)
    normalized_since = _parse_date(since_date)
    is_incremental = normalized_since is not None
    stock_context = build_stock_ai_context(
        company,
        target_currency,
        fast_mode=not refresh_company_intelligence,
    )
    profile = fetch_ticker_profile(company, allow_network=allow_profile_network)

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
    profile_summary = _clean_text(profile.get("business_summary"), max_len=420)
    if not company_events and profile_summary:
        company_events.append(
            {
                "date": _iso_date(timezone.now().date()),
                "title": f"{company.name} business profile summary",
                "type": "other",
                "source": "Profile",
                "url": profile.get("website") or company.website,
                "why_it_matters": profile_summary,
                "direction": "neutral",
                "horizon_relevance_5_20d": "medium",
            }
        )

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
            "profile_short_name": profile.get("shortName"),
            "business_summary": _clean_text(profile.get("business_summary"), max_len=1200),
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

