import base64
import json
from datetime import date

from django.db.models import Q
from django.utils import timezone

from news.models import GlobalIntelligenceItem

GLOBAL_CATEGORY_MACRO = GlobalIntelligenceItem.CATEGORY_MACRO
GLOBAL_CATEGORY_SECTOR = GlobalIntelligenceItem.CATEGORY_SECTOR
GLOBAL_CATEGORY_MARKET = GlobalIntelligenceItem.CATEGORY_MARKET
GLOBAL_INTELLIGENCE_CATEGORIES = (
    GLOBAL_CATEGORY_MACRO,
    GLOBAL_CATEGORY_SECTOR,
    GLOBAL_CATEGORY_MARKET,
)
DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE = 6
MAX_GLOBAL_INTELLIGENCE_PAGE_SIZE = 30


def normalize_global_category(value):
    """Normalize requested category aliases to canonical global intelligence categories."""
    candidate = (value or "").strip().lower()
    aliases = {
        "macro": GLOBAL_CATEGORY_MACRO,
        "global": GLOBAL_CATEGORY_MACRO,
        "economy": GLOBAL_CATEGORY_MACRO,
        "sector": GLOBAL_CATEGORY_SECTOR,
        "industry": GLOBAL_CATEGORY_SECTOR,
        "market": GLOBAL_CATEGORY_MARKET,
        "markets": GLOBAL_CATEGORY_MARKET,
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


def serialize_global_intelligence_item(item):
    return {
        "id": item.id,
        "category": item.category,
        "title": item.title,
        "url": item.url,
        "date": item.item_date.isoformat() if item.item_date else None,
        "source": item.source,
        "summary": item.summary,
        "impact_summary": item.impact_summary,
    }


def upsert_global_intelligence_items(category, items):
    """Insert/update global news rows for one category using URL identity."""
    normalized_category = normalize_global_category(category)
    if not normalized_category or not items:
        return 0

    now = timezone.now()
    deduped = {}
    for item in items:
        url = (item.get("url") or "").strip()
        if not url:
            continue
        deduped[url] = item

    if not deduped:
        return 0

    objects = []
    for url, item in deduped.items():
        title = (item.get("title") or "").strip()
        if not title:
            continue
        objects.append(
            GlobalIntelligenceItem(
                category=normalized_category,
                title=title,
                url=url,
                source=(item.get("source") or "").strip(),
                summary=(item.get("summary") or "").strip(),
                impact_summary=(item.get("impact_summary") or "").strip(),
                item_date=parse_item_date(item.get("date")),
                first_seen_at=now,
                last_seen_at=now,
            )
        )

    if not objects:
        return 0

    GlobalIntelligenceItem.objects.bulk_create(
        objects,
        batch_size=500,
        update_conflicts=True,
        update_fields=["title", "source", "summary", "impact_summary", "item_date", "last_seen_at"],
        unique_fields=["category", "url"],
    )
    return len(objects)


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


def fetch_global_intelligence_page(category=None, limit=DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE, cursor=None):
    """Fetch paginated global intelligence rows in strict newest-first order."""
    page_size = max(1, min(int(limit or DEFAULT_GLOBAL_INTELLIGENCE_PAGE_SIZE), MAX_GLOBAL_INTELLIGENCE_PAGE_SIZE))

    queryset = GlobalIntelligenceItem.objects.all()
    normalized_category = normalize_global_category(category)
    if category and not normalized_category:
        return {
            "items": [],
            "next_cursor": None,
            "has_more": False,
        }
    if normalized_category:
        queryset = queryset.filter(category=normalized_category)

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
        "items": [serialize_global_intelligence_item(item) for item in page_items],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }
