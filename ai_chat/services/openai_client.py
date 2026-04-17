import requests
from django.conf import settings


class OpenAIChatError(RuntimeError):
    pass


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

    try:
        response = requests.post(
            endpoint,
            json=payload,
            headers=headers,
            timeout=max(5, settings.OPENAI_TIMEOUT_SECONDS),
        )
    except requests.RequestException as exc:
        raise OpenAIChatError(f"OpenAI request failed: {exc}") from exc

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
