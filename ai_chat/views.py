import json
import logging

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from ai_chat.services import (
    build_home_ai_answer,
    build_home_prediction_answer,
    build_stock_ai_answer,
)
from news.global_intelligence import refresh_global_intelligence_if_stale
from search.models import Company
from users.models import UserWatchlist
from users.services import DEFAULT_WATCHLIST_SIZE, get_effective_preferences

logger = logging.getLogger(__name__)


def chat(request):
    return render(request, "ai_chat/chat.html")


def _parse_chat_payload(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        payload = {}
    question = (payload.get("question") or "").strip()
    history = payload.get("history")
    return {
        "question": question,
        "history": history if isinstance(history, list) else [],
    }


def _homepage_companies_for_request(request):
    if getattr(request.user, "is_authenticated", False):
        watchlist = (
            UserWatchlist.objects.filter(user=request.user)
            .select_related("company")
            .order_by("created_at")[:DEFAULT_WATCHLIST_SIZE]
        )
        companies = [item.company for item in watchlist]
    else:
        companies = list(Company.objects.order_by("?")[:DEFAULT_WATCHLIST_SIZE])
    return companies


@require_POST
def ask_home_ai(request):
    chat_payload = _parse_chat_payload(request)
    if not chat_payload["question"]:
        return JsonResponse({"error": "Question is required."}, status=400)

    preference = get_effective_preferences(request)
    companies = _homepage_companies_for_request(request)
    answer_payload = build_home_ai_answer(
        companies,
        chat_payload["question"],
        preference.currency,
        history=chat_payload["history"],
    )
    return JsonResponse(answer_payload)


@require_POST
def ask_home_prediction(request):
    if not getattr(request.user, "is_authenticated", False):
        return JsonResponse({"error": "Authentication is required for paper portfolio predictions."}, status=401)

    chat_payload = _parse_chat_payload(request)
    try:
        refresh_global_intelligence_if_stale(force=True)
    except Exception as exc:
        logger.warning("Forced global intelligence refresh failed before prediction: %s", exc)
    preference = get_effective_preferences(request)
    companies = _homepage_companies_for_request(request)
    answer_payload = build_home_prediction_answer(
        request.user,
        companies,
        preference.currency,
        history=chat_payload["history"],
    )
    return JsonResponse(answer_payload)


@require_POST
def ask_stock_ai(request, ticker):
    chat_payload = _parse_chat_payload(request)
    if not chat_payload["question"]:
        return JsonResponse({"error": "Question is required."}, status=400)

    company = get_object_or_404(Company, ticker__iexact=ticker)
    preference = get_effective_preferences(request)
    answer_payload = build_stock_ai_answer(
        company,
        chat_payload["question"],
        preference.currency,
        history=chat_payload["history"],
    )
    return JsonResponse(answer_payload)
