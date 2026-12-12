"""
LLM access — the ONE place providers/models are chosen.

Primary model is Groq `gpt-oss-120b`; `gpt-oss-20b` is the fallback. Keeping this
isolated means swapping providers later is a one-file change. `safe_structured_invoke`
adds the "retry with a fallback model on malformed output" behaviour, and returns
None (never fabricated data) if both models fail.
"""

from __future__ import annotations

import time
from typing import Callable, Optional, Type

from langchain_groq import ChatGroq
from pydantic import BaseModel

from scout.config import Config


def make_llm(config: Optional[Config] = None, *, fallback: bool = False,
             temperature: float = 0.0) -> ChatGroq:
    """Build a Groq chat model. `fallback=True` selects the smaller fallback model."""
    cfg = config or Config.from_env()
    model = cfg.groq_fallback_model if fallback else cfg.groq_model
    # max_retries=0: hidden SDK retries would escape the call budget. Retrying is
    # done by safe_structured_invoke (fallback model), where each attempt is counted.
    return ChatGroq(model=model, temperature=temperature, max_retries=0)


MAX_WAIT_SECONDS = 30.0
ATTEMPTS_PER_MODEL = 2


def rate_limit_wait(error: Exception) -> Optional[float]:
    """Seconds to wait if `error` is a rate limit (HTTP 429), else None."""
    if getattr(error, "status_code", None) != 429:
        return None
    headers = getattr(getattr(error, "response", None), "headers", None) or {}
    try:
        seconds = float(headers.get("retry-after"))
    except (TypeError, ValueError):
        seconds = 10.0
    return min(max(seconds, 0.0), MAX_WAIT_SECONDS)


def safe_structured_invoke(schema: Type[BaseModel], prompt, config: Optional[Config] = None,
                           *, _make: Callable = make_llm, _sleep: Callable = time.sleep):
    """Ask the LLM for `schema`-shaped output. Malformed output is retried once on
    the primary model, then the fallback model is tried; if both fail return None
    so callers degrade honestly instead of fabricating data.

    `_make` is injectable so the fallback logic can be unit-tested without a network.
    """
    cfg = config or Config.from_env()
    for use_fallback in (False, True):
        for attempt in range(ATTEMPTS_PER_MODEL):
            error = None
            try:
                llm = _make(cfg, fallback=use_fallback)
                result = llm.with_structured_output(schema).invoke(prompt)
                if result is not None:  # None = the model produced nothing usable
                    return result
            except Exception as caught:
                error = caught
            if attempt + 1 == ATTEMPTS_PER_MODEL:
                break
            wait = rate_limit_wait(error)
            if wait is not None:
                _sleep(wait)
            elif use_fallback or getattr(error, "status_code", None) in (401, 403):
                break  # the validation retry is for the primary; auth errors never recover
    return None
