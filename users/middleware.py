from django.utils import translation

from .services import ensure_demo_admin_user, get_or_create_preferences


class UserPreferenceMiddleware:
    """
    Activates per-user language and exposes selected currency on request.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ensure_demo_admin_user()
        preference = get_or_create_preferences(getattr(request, "user", None))
        language = getattr(preference, "language", "en")
        currency = getattr(preference, "currency", "USD")

        translation.activate(language)
        request.LANGUAGE_CODE = language
        request.selected_currency = currency
        request.user_preference = preference

        response = self.get_response(request)
        response.set_cookie("django_language", language)
        translation.deactivate()
        return response
