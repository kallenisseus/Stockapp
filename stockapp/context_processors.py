from stockapp.currency import SUPPORTED_CURRENCIES
from .market_data import get_market_indexes
from users.services import get_effective_preferences

def stock_indexes(request):
    return {"indexes": get_market_indexes()}


def user_preferences(request):
    preference = getattr(request, "user_preference", None) or get_effective_preferences(
        request
    )
    return {
        "selected_currency": getattr(preference, "currency", "USD"),
        "selected_language": getattr(preference, "language", "en"),
        "supported_currencies": SUPPORTED_CURRENCIES,
    }
