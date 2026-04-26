"""Structured LLM call utilities for company-analysis generation."""

import json
import time

from ai_chat.services.ai_common.openai_client import OpenAIChatError, openai_chat_completion

def _extract_json_object(raw_text):
    text = str(raw_text or "").strip()
    if not text:
        return None

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except Exception:
        return None
    return parsed if isinstance(parsed, dict) else None

def _response_format(schema_name, schema):
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema_name,
            "strict": True,
            "schema": schema,
        },
    }

def _run_structured_llm(*, system_prompt, user_prompt, schema_name, schema):
    started = time.monotonic()
    result = openai_chat_completion(
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        response_format=_response_format(schema_name, schema),
    )
    latency_ms = int((time.monotonic() - started) * 1000)
    parsed = _extract_json_object(result["answer"])
    if not isinstance(parsed, dict):
        raise OpenAIChatError("Structured company analysis response was not valid JSON object.")
    return {
        "raw_response": result["answer"],
        "parsed_payload": parsed,
        "model": result.get("model") or "",
        "latency_ms": latency_ms,
    }

