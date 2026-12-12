"""
Adzuna job search: a cached, budget-aware, key-safe client plus the `search_jobs` tool.

Protecting the small test quota is the point of most of this file:
  * successful responses are cached to disk, and a cache hit costs nothing;
  * every live attempt (retries included) counts against a per-run budget and
    against a total that is remembered on disk across runs;
  * a 429 or an auth failure stops all further live calls.

Failures are reported as an error code on the result, never as made-up postings.
Exception text is never surfaced, because request URLs contain the API keys.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import time
from typing import Callable, Optional, Protocol
from urllib.parse import urlsplit, urlunsplit

import requests
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, Field

from scout.config import Config
from scout.state import Posting

BASE_URL = "https://api.adzuna.com/v1/api/jobs"
DEFAULT_CACHE_DIR = pathlib.Path(__file__).resolve().parents[2] / ".cache" / "adzuna"
COUNTRIES = frozenset("at au be br ca ch de es fr gb in it mx nl nz pl sg us za".split())

TIMEOUT_SECONDS = 20
MAX_ATTEMPTS = 2  # one retry, for timeouts / connection errors / 5xx only
BACKOFF_SECONDS = 1.0


class SearchResult(BaseModel):
    """Outcome of one search. `error` is a short code, or None on success."""
    postings: list[Posting] = Field(default_factory=list)
    match_count: Optional[int] = None  # matches for THIS query, not market size
    from_cache: bool = False
    api_calls: int = 0                 # live attempts this search used
    error: Optional[str] = None


class JobSearchProvider(Protocol):
    """What the agent needs from a job board; another provider implements this."""

    def search(
        self, what: str, where: str, country: str,
        max_days_old: Optional[int] = None, page: int = 1,
    ) -> SearchResult: ...


class AdzunaClient:
    """One instance per agent run; `calls_made` is that run's live-call count."""

    def __init__(
        self,
        config: Optional[Config] = None,
        cache_dir: pathlib.Path = DEFAULT_CACHE_DIR,
        app_id: Optional[str] = None,
        app_key: Optional[str] = None,
        http_get: Callable = requests.get,
        sleep: Callable[[float], None] = time.sleep,
        offline: bool = False,
    ):
        self.config = config or Config.from_env()
        self.cache_dir = pathlib.Path(cache_dir)
        self._app_id = os.getenv("ADZUNA_APP_ID", "") if app_id is None else app_id
        self._app_key = os.getenv("ADZUNA_APP_KEY", "") if app_key is None else app_key
        self._http_get = http_get
        self._sleep = sleep
        self._offline = offline
        self._blocked: Optional[str] = None  # set once live calls must stop
        self.calls_made = 0

    # ── public ──────────────────────────────────────────────────────────────
    def search(
        self, what: str, where: str, country: str,
        max_days_old: Optional[int] = None, page: int = 1,
    ) -> SearchResult:
        what, where, country = what.strip(), where.strip(), country.strip().lower()
        # No default country and no blank location: either would silently widen the search.
        if not what or not where or country not in COUNTRIES:
            return SearchResult(error="invalid_query")

        path = self._cache_path(what, where, country, max_days_old, page)
        cached = _read_json(path)
        if cached is not None and isinstance(cached.get("results"), list):
            return _to_result(cached, from_cache=True)

        if self._offline:
            # An undated cached search is still usable: dates are filtered locally. Its
            # match count belongs to a different range, so it is not reported.
            undated = _read_json(self._cache_path(what, where, country, None, page))
            if undated is not None and isinstance(undated.get("results"), list):
                return _to_result({**undated, "count": None}, from_cache=True)
            return SearchResult(error="not_cached")

        if not (self._app_id and self._app_key):
            return SearchResult(error="missing_keys")

        params = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "results_per_page": self.config.results_per_page,
            "what": what,
            "where": where,
        }
        if max_days_old is not None:
            params["max_days_old"] = max_days_old

        data, error, used = self._fetch(f"{BASE_URL}/{country}/search/{page}", params)
        if data is None:
            return SearchResult(error=error, api_calls=used)

        clean = _sanitize(data)
        _write_json(path, clean)
        return _to_result(clean, from_cache=False, api_calls=used)

    @property
    def total_calls_used(self) -> int:
        """Live calls ever made from this cache directory. Unreadable ledger = exhausted."""
        ledger = self.cache_dir / "usage.json"
        if not ledger.exists():
            return 0
        used = (_read_json(ledger) or {}).get("live_calls")
        return used if isinstance(used, int) else self.config.max_total_api_calls

    # ── internals ───────────────────────────────────────────────────────────
    def _budget_block(self) -> Optional[str]:
        if self._blocked:
            return self._blocked
        if self.calls_made >= self.config.max_api_calls:
            return "run_budget"
        if self.total_calls_used >= self.config.max_total_api_calls:
            return "total_budget"
        return None

    def _count_call(self) -> None:
        total = self.total_calls_used + 1
        self.calls_made += 1
        _write_json(self.cache_dir / "usage.json", {"live_calls": total})

    def _fetch(self, url: str, params: dict) -> tuple[Optional[dict], Optional[str], int]:
        """Returns (data, error, live attempts used)."""
        error: Optional[str] = None
        used = 0
        for attempt in range(MAX_ATTEMPTS):
            block = self._budget_block()
            if block:
                return None, error or block, used
            if attempt:
                self._sleep(BACKOFF_SECONDS)

            self._count_call()  # before the request, so a crash cannot under-count
            used += 1
            try:
                response = self._http_get(url, params=params, timeout=TIMEOUT_SECONDS)
            except (requests.Timeout, requests.ConnectionError):
                error = "network_error"
                continue
            except requests.RequestException:
                return None, "network_error", used

            status = response.status_code
            if status >= 500:
                error = "server_error"
                continue
            if status == 429:
                self._blocked = "quota_exhausted"
                return None, self._blocked, used
            if status in (401, 403):
                self._blocked = "auth_failed"
                return None, self._blocked, used
            if status != 200:
                return None, "http_error", used

            try:
                data = response.json()
            except ValueError:
                return None, "bad_response", used
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                return None, "bad_response", used
            return data, None, used
        return None, error, used

    def _cache_path(
        self, what: str, where: str, country: str, max_days_old: Optional[int], page: int
    ) -> pathlib.Path:
        key = json.dumps(
            [country, what.lower(), where.lower(), max_days_old, page, self.config.results_per_page]
        )
        return self.cache_dir / f"search_{hashlib.sha256(key.encode()).hexdigest()[:24]}.json"


# ── response handling ───────────────────────────────────────────────────────
_KEPT_FIELDS = (
    "id", "title", "description", "salary_min", "salary_max",
    "salary_is_predicted", "created", "contract_time",
)
_KEPT_NESTED = {
    "company": ("display_name",),
    "location": ("display_name", "area"),
    "category": ("label",),
}


def _strip_tracking(url: object) -> Optional[str]:
    """Drop utm_* query parameters: Adzuna puts the caller's app id in utm_source."""
    if not isinstance(url, str):
        return None
    parts = urlsplit(url)
    query = "&".join(p for p in parts.query.split("&") if not p.startswith("utm_"))
    return urlunsplit(parts._replace(query=query))


def _sanitize(data: dict) -> dict:
    """Keep only the fields we use, so tokens and tracking ids are never stored."""
    results = []
    for raw in data["results"]:
        if not isinstance(raw, dict):
            continue
        row = {k: raw[k] for k in _KEPT_FIELDS if k in raw}
        for field, subs in _KEPT_NESTED.items():
            if isinstance(raw.get(field), dict):
                row[field] = {sub: raw[field].get(sub) for sub in subs}
        row["redirect_url"] = _strip_tracking(raw.get("redirect_url"))
        results.append(row)
    count = data.get("count")
    return {"count": count if isinstance(count, int) else None, "results": results}


def _to_result(data: dict, from_cache: bool, api_calls: int = 0) -> SearchResult:
    postings = []
    for raw in data["results"]:
        if not raw.get("id"):
            continue  # cannot be deduplicated or cited as evidence
        try:
            postings.append(Posting.from_adzuna(raw))
        except ValueError:  # pydantic validation error: skip the malformed row
            continue
    return SearchResult(
        postings=postings, match_count=data.get("count"),
        from_cache=from_cache, api_calls=api_calls,
    )


def _read_json(path: pathlib.Path) -> Optional[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


# ── LangChain tool ──────────────────────────────────────────────────────────
def make_search_jobs_tool(
    provider: JobSearchProvider, max_days_old: Optional[int] = None, page: int = 1
) -> BaseTool:
    """Build the model-facing tool. The model picks what/where/country; the date
    window and page come from the search plan, not from the model. Invoked with a tool
    call, it returns a ToolMessage whose `.artifact` is the full SearchResult."""

    @tool(response_format="content_and_artifact")
    def search_jobs(what: str, where: str, country: str) -> tuple[str, SearchResult]:
        """Search live job postings.

        Args:
            what: job title or keywords, e.g. "data analyst".
            where: city or region exactly as approved by the user.
            country: 2-letter Adzuna country code, e.g. "in", "us", "gb".
        """
        result = provider.search(what, where, country, max_days_old=max_days_old, page=page)
        query = f"'{what}' in '{where}' ({country})"
        if result.error:
            return f"Search failed for {query}: {result.error}. No postings returned.", result
        source = "cache" if result.from_cache else "live"
        return (
            f"{query}: {len(result.postings)} postings returned from {source}; "
            f"{result.match_count} matches for this query.",
            result,
        )

    return search_jobs
