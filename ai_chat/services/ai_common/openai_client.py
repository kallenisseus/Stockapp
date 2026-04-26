import random
import time

import requests
from django.conf import settings


class OpenAIChatError(RuntimeError):
    pass


def _retry_after_seconds(response):
    if response is None:
        return None
    retry_after = response.headers.get("Retry-After")
    if not retry_after:
        return None
    try:
        return max(float(retry_after), 0.0)
    except Exception:
        return None


def _backoff_seconds(attempt, response=None):
    retry_after = _retry_after_seconds(response)
    if retry_after is not None:
        return retry_after
    base = float(getattr(settings, "OPENAI_RETRY_BACKOFF_SECONDS", 0.6))
    jitter = random.uniform(0.0, 0.25)
    return max(base * (2 ** max(attempt, 0)) + jitter, 0.0)


def _is_retryable_status(status_code):
    return status_code in {429, 500, 502, 503, 504}


def openai_chat_completion(messages, *, temperature=0.2, response_format=None):
    if not settings.OPENAI_API_KEY:
        raise OpenAIChatError("OPENAI_API_KEY is not configured.")

    endpoint = f"{settings.OPENAI_API_BASE}/chat/completions"
    payload = {
        "model": settings.OPENAI_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    if response_format is not None:
        payload["response_format"] = response_format
    headers = {
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }

    max_retries = max(int(getattr(settings, "OPENAI_MAX_RETRIES", 2)), 0)
    timeout_seconds = max(5, settings.OPENAI_TIMEOUT_SECONDS)
    response = None
    request_exception = None
    for attempt in range(max_retries + 1):
        request_exception = None
        response = None
        try:
            response = requests.post(
                endpoint,
                json=payload,
                headers=headers,
                timeout=timeout_seconds,
            )
        except requests.RequestException as exc:
            request_exception = exc

        if request_exception is None and response is not None and response.ok:
            break

        should_retry = False
        if request_exception is not None:
            should_retry = attempt < max_retries
        elif response is not None:
            should_retry = _is_retryable_status(response.status_code) and attempt < max_retries

        if not should_retry:
            break
        time.sleep(_backoff_seconds(attempt, response=response))

    if request_exception is not None and response is None:
        raise OpenAIChatError(f"OpenAI request failed after retries: {request_exception}") from request_exception

    if response is None:
        raise OpenAIChatError("OpenAI request failed: no response object was returned.")

    if not response.ok:
        error_message = f"OpenAI returned HTTP {response.status_code}"
        try:
            data = response.json()
            details = data.get("error", {}).get("message")
            if details:
                error_message = f"{error_message}: {details}"
        except Exception:
            pass
        raise OpenAIChatError(error_message)

    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:
        raise OpenAIChatError("OpenAI response payload was not in expected format.") from exc

    return {
        "answer": content.strip(),
        "model": data.get("model") or settings.OPENAI_MODEL,
    }

