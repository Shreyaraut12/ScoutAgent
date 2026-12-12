"""Tests for scout.llm — model selection and the fallback logic (no network)."""

from scout import llm as llm_mod
from scout.config import Config
from scout.state import RoleQuery


def _model_of(llm):
    return getattr(llm, "model_name", None) or getattr(llm, "model", None)


def test_make_llm_selects_primary_and_fallback_models(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_dummy_for_construction")
    cfg = Config()
    assert _model_of(llm_mod.make_llm(cfg)) == cfg.groq_model
    assert _model_of(llm_mod.make_llm(cfg, fallback=True)) == cfg.groq_fallback_model


# --- fallback logic with fake models (no API calls) ---
class _Good:
    def with_structured_output(self, schema):
        return self

    def invoke(self, prompt):
        return RoleQuery(role="Data Analyst", location="Bangalore", country="in")


class _Bad:
    def with_structured_output(self, schema):
        return self

    def invoke(self, prompt):
        raise ValueError("malformed output")


def test_safe_structured_invoke_uses_primary_when_it_works():
    out = llm_mod.safe_structured_invoke(RoleQuery, "x", Config(), _make=lambda cfg, fallback=False: _Good())
    assert out.role == "Data Analyst"


def test_safe_structured_invoke_falls_back_on_primary_failure():
    def fake_make(cfg, fallback=False):
        return _Good() if fallback else _Bad()
    out = llm_mod.safe_structured_invoke(RoleQuery, "x", Config(), _make=fake_make)
    assert out.role == "Data Analyst"


def test_safe_structured_invoke_returns_none_when_all_fail():
    out = llm_mod.safe_structured_invoke(RoleQuery, "x", Config(), _make=lambda cfg, fallback=False: _Bad())
    assert out is None


# --- rate limits: wait as told, retry once per model, every attempt visible ---
class _RateLimited(Exception):
    status_code = 429

    def __init__(self, retry_after):
        self.response = type("R", (), {"headers": {"retry-after": retry_after}})()


def _scripted(*outcomes):
    """A model factory whose successive invocations follow `outcomes`."""
    remaining, models = list(outcomes), []

    class _Model:
        def with_structured_output(self, schema):
            return self

        def invoke(self, prompt):
            outcome = remaining.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    def make(cfg, fallback=False):
        models.append("fallback" if fallback else "primary")
        return _Model()

    return make, models


def _invoke(*outcomes):
    make, models = _scripted(*outcomes)
    waits = []
    out = llm_mod.safe_structured_invoke(RoleQuery, "x", Config(), _make=make, _sleep=waits.append)
    return out, models, waits


def test_rate_limit_waits_then_retries_the_same_model():
    out, models, waits = _invoke(_RateLimited("5"), "ok")

    assert (out, models, waits) == ("ok", ["primary", "primary"], [5.0])


def test_repeated_rate_limit_moves_to_fallback_and_long_waits_are_capped():
    out, models, waits = _invoke(_RateLimited("900"), _RateLimited(None), "ok")

    assert out == "ok" and models == ["primary", "primary", "fallback"]
    assert waits == [30.0]


def test_other_errors_do_not_wait():
    out, models, waits = _invoke(ValueError("bad"), "ok")

    assert (out, models, waits) == ("ok", ["primary", "fallback"], [])
