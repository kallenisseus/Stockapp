import base64
import json
from datetime import date

from django.db.models import Q
from django.utils import timezone

from news.models import CompanyIntelligenceItem

INTELLIGENCE_CATEGORY_REPORTS = CompanyIntelligenceItem.CATEGORY_REPORTS
INTELLIGENCE_CATEGORY_NEWS = CompanyIntelligenceItem.CATEGORY_NEWS
INTELLIGENCE_CATEGORY_INSIDER = CompanyIntelligenceItem.CATEGORY_INSIDER
INTELLIGENCE_CATEGORIES = (
    INTELLIGENCE_CATEGORY_REPORTS,
    INTELLIGENCE_CATEGORY_NEWS,
    INTELLIGENCE_CATEGORY_INSIDER,
)
DEFAULT_INTELLIGENCE_PAGE_SIZE = 6
MAX_INTELLIGENCE_PAGE_SIZE = 30


def normalize_intelligence_category(value):
    candidate = (value or "").strip().lower()
    aliases = {
        "reports": INTELLIGENCE_CATEGORY_REPORTS,
        "report": INTELLIGENCE_CATEGORY_REPORTS,
        "filings": INTELLIGENCE_CATEGORY_REPORTS,
        "news": INTELLIGENCE_CATEGORY_NEWS,
        "official_updates": INTELLIGENCE_CATEGORY_NEWS,
        "official": INTELLIGENCE_CATEGORY_NEWS,
        "insider": INTELLIGENCE_CATEGORY_INSIDER,
        "insider_trades": INTELLIGENCE_CATEGORY_INSIDER,
        "insider_items": INTELLIGENCE_CATEGORY_INSIDER,
    }
    return aliases.get(candidate)


def parse_item_date(value):
    if isinstance(value, date):
        return value
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def serialize_intelligence_item(item):
    payload = {
        "id": item.id,
        "title": item.title,
        "url": item.url,
        "date": item.item_date.isoformat() if item.item_date else None,
        "source": item.source,
        "form": item.form_label or None,
        "summary": item.ai_summary or "",
        "why_it_matters": item.ai_why_it_matters or "",
        "direction": item.ai_direction or "",
        "horizon_relevance_5_20d": item.ai_horizon_relevance or "",
        "summary_generated_at": item.ai_summary_generated_at.isoformat() if item.ai_summary_generated_at else None,
    }
    if item.category == INTELLIGENCE_CATEGORY_REPORTS:
        payload["report_excerpt"] = item.report_excerpt or ""
        payload["report_summary"] = item.report_summary or {}
        payload["report_summary_schema_version"] = item.report_summary_schema_version
    return payload


def _item_identity(item):
    url = (item.get("url") or "").strip()
    return url if url else None


def latest_saved_item_date(company, category):
    normalized_category = normalize_intelligence_category(category)
    if not normalized_category:
        return None
    return (
        CompanyIntelligenceItem.objects.filter(
            company=company,
            category=normalized_category,
            item_date__isnull=False,
        )
        .order_by("-item_date", "-id")
        .values_list("item_date", flat=True)
        .first()
    )


def latest_saved_item_dates(company):
    return {
        category: latest_saved_item_date(company, category)
        for category in INTELLIGENCE_CATEGORIES
    }


def create_company_intelligence_items(company, category, items, *, min_item_date=None):
    """Create only new intelligence rows and skip URLs already stored.

    Existing rows are intentionally left untouched. Generated AI fields are
    attached to the original row once and should not churn just because a source
    still lists the same URL on a later refresh.
    """
    normalized_category = normalize_intelligence_category(category)
    if not normalized_category or not items:
        return []

    now = timezone.now()
    deduped_by_url = {}
    for item in items:
        url_key = _item_identity(item)
        if not url_key:
            continue
        deduped_by_url[url_key] = item

    if not deduped_by_url:
        return []

    existing_urls = set(
        CompanyIntelligenceItem.objects.filter(
            company=company,
            category=normalized_category,
            url__in=list(deduped_by_url.keys()),
        ).values_list("url", flat=True)
    )

    objects = []
    for url_key, item in deduped_by_url.items():
        if url_key in existing_urls:
            continue
        title = (item.get("title") or "").strip()
        if not title:
            continue

        parsed_item_date = parse_item_date(item.get("date")) or now.date()
        if min_item_date is not None and parsed_item_date and parsed_item_date < min_item_date:
            continue

        objects.append(
            CompanyIntelligenceItem(
                company=company,
                category=normalized_category,
                title=title,
                url=url_key,
                source=(item.get("source") or "").strip(),
                form_label=(item.get("form") or "").strip(),
                item_date=parsed_item_date,
                first_seen_at=now,
                last_seen_at=now,
            )
        )

    if not objects:
        return []

    CompanyIntelligenceItem.objects.bulk_create(
        objects,
        batch_size=500,
        ignore_conflicts=True,
    )
    created_urls = [row.url for row in objects]
    return list(
        CompanyIntelligenceItem.objects.filter(
            company=company,
            category=normalized_category,
            url__in=created_urls,
        ).order_by("-item_date", "-id")
    )


def _encode_cursor(item):
    payload = {
        "d": item.item_date.isoformat() if item.item_date else None,
        "i": item.id,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor):
    if not cursor:
        return None
    try:
        normalized = cursor + "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode(normalized.encode("ascii")).decode("utf-8")
        payload = json.loads(decoded)
        cursor_id = int(payload.get("i"))
        cursor_date = parse_item_date(payload.get("d"))
        return {"id": cursor_id, "date": cursor_date}
    except Exception:
        return None


def fetch_company_intelligence_page(company, category, limit=DEFAULT_INTELLIGENCE_PAGE_SIZE, cursor=None):
    normalized_category = normalize_intelligence_category(category)
    if not normalized_category:
        return {
            "items": [],
            "next_cursor": None,
            "has_more": False,
        }

    page_size = max(1, min(int(limit or DEFAULT_INTELLIGENCE_PAGE_SIZE), MAX_INTELLIGENCE_PAGE_SIZE))
    queryset = CompanyIntelligenceItem.objects.filter(
        company=company,
        category=normalized_category,
    )

    cursor_payload = _decode_cursor(cursor)
    if cursor_payload is not None:
        cursor_id = cursor_payload["id"]
        cursor_date = cursor_payload["date"]
        if cursor_date is None:
            queryset = queryset.filter(item_date__isnull=True, id__lt=cursor_id)
        else:
            queryset = queryset.filter(
                Q(item_date__lt=cursor_date)
                | Q(item_date=cursor_date, id__lt=cursor_id)
                | Q(item_date__isnull=True)
            )

    rows = list(queryset.order_by("-item_date", "-id")[: page_size + 1])
    has_more = len(rows) > page_size
    page_items = rows[:page_size]
    next_cursor = _encode_cursor(page_items[-1]) if has_more and page_items else None

    return {
        "items": [serialize_intelligence_item(item) for item in page_items],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def build_company_intelligence_initial_sections(company, page_size=DEFAULT_INTELLIGENCE_PAGE_SIZE):
    return {
        category: fetch_company_intelligence_page(company, category, limit=page_size)
        for category in INTELLIGENCE_CATEGORIES
    }
