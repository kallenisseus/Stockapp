"""Shared schema helpers for strict OpenAI structured outputs."""


def response_format(schema_name, schema):
    """Wrap a JSON schema in the OpenAI response_format envelope."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema_name,
            "schema": schema,
            "strict": True,
        },
    }

