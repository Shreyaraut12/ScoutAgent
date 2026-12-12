"""
LLM access — the ONE place providers/models are chosen.

Primary model is Groq `gpt-oss-120b`; `gpt-oss-20b` is the fallback. Keeping this
isolated means swapping providers later is a one-file change. `safe_structured_invoke`
adds the "retry with a fallback model on malformed output" behaviour, and returns
None (never fabricated data) if both models fail.
"""

from __future__ import annotations

from typing import Callable, Optional, Type

from langchain_groq import ChatGroq
from pydantic import BaseModel

from scout.config import Config


def make_llm(config: Optional[Config] = None, *, fallback: bool = False,
             temperature: float = 0.0) -> ChatGroq:
    """Build a Groq chat model. `fallback=True` selects the smaller fallback model."""
    cfg = config or Config.from_env()
    model = cfg.groq_fallback_model if fallback else cfg.groq_model
    return ChatGroq(model=model, temperature=temperature)


def safe_structured_invoke(schema: Type[BaseModel], prompt, config: Optional[Config] = None,
                           *, _make: Callable = make_llm):
    """Ask the LLM for `schema`-shaped output. Try the primary model; on any
    failure (e.g. malformed output) try the fallback model; if both fail return
    None so callers degrade honestly instead of fabricating data.

    `_make` is injectable so the fallback logic can be unit-tested without a network.
    """
    cfg = config or Config.from_env()
    for use_fallback in (False, True):
        try:
            llm = _make(cfg, fallback=use_fallback)
            return llm.with_structured_output(schema).invoke(prompt)
        except Exception:
            continue
    return None
