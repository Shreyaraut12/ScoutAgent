"""Adzuna tool tests. All offline: HTTP is a scripted fake, so no quota is spent."""

import json
import pathlib

import pytest
import requests

from scout.config import Config
from scout.tools.adzuna import AdzunaClient, make_search_jobs_tool

FIXTURE = json.loads(
    (pathlib.Path(__file__).parent / "fixtures" / "adzuna_search.json").read_text(encoding="utf-8")
)
APP_ID, APP_KEY = "TEST_APP_ID", "TEST_APP_KEY"
QUERY = {"what": "data analyst", "where": "Bangalore", "country": "in"}


class FakeResponse:
    def __init__(self, status_code=200, payload=FIXTURE):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeHTTP:
    """Returns (or raises) each scripted outcome in turn and records the calls."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def make_client(tmp_path):
    def build(*outcomes, app_id=APP_ID, app_key=APP_KEY, **config):
        http = FakeHTTP(*outcomes)
        client = AdzunaClient(
            Config(**config),
            cache_dir=tmp_path,
            app_id=app_id,
            app_key=app_key,
            http_get=http,
            sleep=lambda seconds: None,
        )
        return client, http

    return build


# ── mapping + request ────────────────────────────────────────────────────────
def test_live_search_maps_results_to_postings(make_client):
    client, http = make_client(FakeResponse())
    result = client.search(**QUERY)

    assert [p.id for p in result.postings] == ["1001", "1002"]  # id-less row skipped
    assert result.postings[0].company == "Example Analytics"
    assert result.postings[0].location_area == ["India", "Karnataka", "Bangalore"]
    assert result.match_count == 137
    assert result.from_cache is False
    assert result.api_calls == 1
    assert result.error is None
    url, params = http.calls[0]
    assert url.endswith("/jobs/in/search/1")
    assert params["what"] == "data analyst" and params["where"] == "Bangalore"


def test_max_days_old_is_sent_only_when_given(make_client):
    client, http = make_client(FakeResponse(), FakeResponse())
    client.search(**QUERY)
    client.search(**QUERY, max_days_old=30)

    assert "max_days_old" not in http.calls[0][1]
    assert http.calls[1][1]["max_days_old"] == 30


# ── cache ────────────────────────────────────────────────────────────────────
def test_repeat_query_is_served_from_cache(make_client):
    client, http = make_client(FakeResponse())
    client.search(**QUERY)
    again = client.search(what="  Data Analyst ", where="BANGALORE", country="IN")

    assert again.from_cache is True
    assert again.api_calls == 0
    assert [p.id for p in again.postings] == ["1001", "1002"]
    assert len(http.calls) == 1


def test_cache_is_usable_without_keys_or_budget(make_client):
    first, _ = make_client(FakeResponse())
    first.search(**QUERY)
    offline, http = make_client(app_id="", app_key="", max_api_calls=0)

    result = offline.search(**QUERY)

    assert result.from_cache is True and result.error is None
    assert http.calls == []


def test_corrupt_cache_entry_is_refetched(make_client, tmp_path):
    client, http = make_client(FakeResponse(), FakeResponse())
    client.search(**QUERY)
    for path in tmp_path.glob("search_*.json"):
        path.write_text("{not json", encoding="utf-8")

    assert client.search(**QUERY).from_cache is False
    assert len(http.calls) == 2


def test_credentials_and_tracking_data_never_reach_cache_or_postings(make_client, tmp_path):
    client, _ = make_client(FakeResponse())
    result = client.search(**QUERY)
    stored = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.json"))

    for secret in (APP_ID, APP_KEY, "fake-tracking-token", "utm_"):
        assert secret not in stored
    assert result.postings[0].redirect_url == "https://www.adzuna.in/details/1001"
    assert result.postings[1].redirect_url == "https://www.adzuna.in/land/ad/1002?se=abc&v=xyz"


# ── input rules ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "bad",
    [
        {"what": " "},
        {"where": ""},
        {"country": ""},
        {"country": "xx"},
        {"country": "../in"},
    ],
)
def test_incomplete_or_unsupported_query_is_refused_without_a_call(make_client, bad):
    client, http = make_client()
    result = client.search(**{**QUERY, **bad})

    assert result.error == "invalid_query"
    assert result.postings == []
    assert http.calls == []


def test_missing_keys_make_no_call(make_client):
    client, http = make_client(app_id="", app_key="")

    assert client.search(**QUERY).error == "missing_keys"
    assert http.calls == []


# ── budgets ──────────────────────────────────────────────────────────────────
def test_per_run_budget_blocks_further_live_calls(make_client):
    client, http = make_client(FakeResponse(), max_api_calls=1)
    client.search(**QUERY)

    result = client.search(**{**QUERY, "what": "bi analyst"})

    assert result.error == "run_budget"
    assert len(http.calls) == 1


def test_total_quota_is_remembered_across_clients(make_client):
    first, _ = make_client(FakeResponse(), max_total_api_calls=1)
    first.search(**QUERY)
    second, http = make_client(max_total_api_calls=1)

    result = second.search(**{**QUERY, "what": "bi analyst"})

    assert result.error == "total_budget"
    assert second.total_calls_used == 1
    assert http.calls == []


def test_unreadable_usage_ledger_blocks_live_calls(make_client, tmp_path):
    (tmp_path / "usage.json").write_text("garbage", encoding="utf-8")
    client, http = make_client()

    assert client.search(**QUERY).error == "total_budget"
    assert http.calls == []


# ── failures + retries ───────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "failure", [requests.Timeout(), requests.ConnectionError(), FakeResponse(503, {})]
)
def test_transient_failure_is_retried_and_every_attempt_counted(make_client, failure):
    client, _ = make_client(failure, FakeResponse())
    result = client.search(**QUERY)

    assert result.error is None
    assert result.api_calls == 2
    assert client.calls_made == 2
    assert client.total_calls_used == 2


def test_retries_stop_after_one_and_failure_is_not_cached(make_client, tmp_path):
    client, http = make_client(FakeResponse(500, {}), FakeResponse(500, {}))
    result = client.search(**QUERY)

    assert result.error == "server_error"
    assert result.api_calls == 2
    assert list(tmp_path.glob("search_*.json")) == []


def test_retry_respects_the_run_budget(make_client):
    client, http = make_client(requests.Timeout(), max_api_calls=1)
    result = client.search(**QUERY)

    assert result.error == "network_error"
    assert len(http.calls) == 1


@pytest.mark.parametrize("status,error", [(429, "quota_exhausted"), (401, "auth_failed"), (403, "auth_failed")])
def test_quota_or_auth_failure_stops_all_further_live_calls(make_client, status, error):
    client, http = make_client(FakeResponse(status, {}))

    assert client.search(**QUERY).error == error
    assert client.search(**{**QUERY, "what": "bi analyst"}).error == error
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "response",
    [FakeResponse(400, {}), FakeResponse(200, ValueError("not json")), FakeResponse(200, {"oops": 1})],
)
def test_bad_request_or_bad_body_is_not_retried_or_cached(make_client, tmp_path, response):
    client, http = make_client(response)
    result = client.search(**QUERY)

    assert result.error in {"http_error", "bad_response"}
    assert result.postings == []
    assert len(http.calls) == 1
    assert list(tmp_path.glob("search_*.json")) == []


def test_network_error_text_cannot_leak_keys(make_client):
    boom = requests.ConnectionError(f"failed: ?app_id={APP_ID}&app_key={APP_KEY}")
    client, _ = make_client(boom, boom)
    result = client.search(**QUERY)

    assert APP_KEY not in result.model_dump_json()


# ── LangChain tool ───────────────────────────────────────────────────────────
def test_tool_requires_all_three_arguments(make_client):
    tool = make_search_jobs_tool(make_client()[0])

    assert tool.name == "search_jobs"
    schema = tool.get_input_schema().model_json_schema()
    assert set(schema["required"]) == {"what", "where", "country"}


def test_tool_gives_model_a_summary_and_code_the_postings(make_client):
    client, _ = make_client(FakeResponse())
    tool = make_search_jobs_tool(client, max_days_old=30)

    message = tool.invoke({"type": "tool_call", "id": "c1", "name": "search_jobs", "args": QUERY})

    assert "137" in message.content and "live" in message.content
    assert "SQL" not in message.content  # job text is not fed back to the fetch model
    assert [p.id for p in message.artifact.postings] == ["1001", "1002"]


def test_tool_reports_errors_without_inventing_results(make_client):
    client, _ = make_client(app_id="", app_key="")
    tool = make_search_jobs_tool(client)

    message = tool.invoke({"type": "tool_call", "id": "c1", "name": "search_jobs", "args": QUERY})

    assert "missing_keys" in message.content
    assert message.artifact.postings == []
