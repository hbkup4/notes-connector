"""Single server-side wrapper for every Context.dev call.

SDKs read CONTEXT_DEV_API_KEY from the environment. Never log the key.
On 429 honor Retry-After; retry 408/5xx with bounded backoff; do not retry 4xx validation.
"""

from __future__ import annotations

import os
import time
from typing import Any

from context.dev import ContextDev
from context.dev import APIStatusError

from genio_notes_glean.env import load_env

_MAX_RETRIES = 3


def _client() -> ContextDev:
    load_env()
    key = os.environ.get("CONTEXT_DEV_API_KEY")
    if not key:
        raise RuntimeError(
            "CONTEXT_DEV_API_KEY is not set. Copy .env.example to .env "
            "and add a key from https://www.context.dev/dashboard/api-keys"
        )
    return ContextDev(api_key=key)


def _retry_after_seconds(error: APIStatusError, attempt: int) -> float:
    headers = getattr(error, "response", None)
    header_map = getattr(headers, "headers", None) if headers is not None else None
    if header_map is not None:
        raw = header_map.get("Retry-After") or header_map.get("retry-after")
        if raw:
            try:
                return max(0.0, float(raw))
            except ValueError:
                pass
    return float(2**attempt)


def _call(fn, *args, **kwargs):
    last: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            return fn(*args, **kwargs)
        except APIStatusError as error:
            last = error
            status = getattr(error, "status_code", None)
            if status == 429:
                time.sleep(_retry_after_seconds(error, attempt))
                continue
            if status in (408, 500, 502, 503, 504) and attempt < _MAX_RETRIES - 1:
                time.sleep(2**attempt)
                continue
            raise
    assert last is not None
    raise last


def web_extract(
    url: str,
    schema: dict[str, Any],
    *,
    instructions: str | None = None,
    max_pages: int = 1,
    max_depth: int = 0,
    fact_check: bool = True,
    timeout_ms: int = 60000,
) -> Any:
    """POST /web/extract — structured JSON from a site. 10 credits.

    Docs: https://docs.context.dev/api-reference/web-extraction/extract
    """
    client = _client()
    kwargs: dict[str, Any] = {
        "url": url,
        "schema": schema,
        "max_pages": max_pages,
        "max_depth": max_depth,
        "fact_check": fact_check,
        "timeout_ms": timeout_ms,
    }
    if instructions:
        kwargs["instructions"] = instructions
    return _call(client.web.extract, **kwargs)


def web_search(query: str, *, num_results: int = 10, timeout_ms: int = 30000) -> Any:
    """POST /web/search — 1 credit per 10 results.

    Docs: https://docs.context.dev/api-reference/web-scraping/search
    """
    client = _client()
    return _call(
        client.web.search,
        query=query,
        num_results=num_results,
        timeout_ms=timeout_ms,
    )
