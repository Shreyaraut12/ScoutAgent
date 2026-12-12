"""What nodes need from outside (LLM, job provider, clock), injectable for tests."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from scout.config import Config
from scout.llm import make_llm, safe_structured_invoke
from scout.tools.adzuna import AdzunaClient


class _BudgetSpent(Exception):
    pass


@dataclass(frozen=True)
class Deps:
    config: Config
    make_llm: Callable = make_llm
    make_provider: Callable = AdzunaClient          # make_provider(config)
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    sleep: Callable[[float], None] = time.sleep    # rate-limit waits

    def structured(self, schema, messages, used: int, reserve: int = 0):
        """Structured LLM call. Every attempt, fallback included, counts against
        the budget; `reserve` calls are left for later nodes.
        Returns (result or None, calls used so far)."""
        limit = self.config.max_llm_calls - reserve

        def counted(config, fallback=False):
            nonlocal used
            if used >= limit:
                raise _BudgetSpent
            used += 1
            return self.make_llm(config, fallback=fallback)

        result = safe_structured_invoke(
            schema, messages, self.config, _make=counted, _sleep=self.sleep)
        return result, used
