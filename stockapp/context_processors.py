
from .market_data import get_market_indexes
from users.services import get_or_create_preferences

def stock_indexes(request):
    return {"indexes": get_market_indexes()}


def user_preferences(request):
    preference = getattr(request, "user_preference", None) or get_or_create_preferences(
        getattr(request, "user", None)
    )
    return {
        "selected_currency": getattr(preference, "currency", "USD"),
        "selected_language": getattr(preference, "language", "en"),
    }
