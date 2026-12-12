"""Tests for scout.config — defaults and environment overrides."""

from scout.config import Config


def test_config_defaults():
    cfg = Config()
    assert cfg.max_api_calls == 8
    assert cfg.max_llm_calls == 12
    assert cfg.enough_postings == 50 and cfg.floor_postings == 25
    assert cfg.conf_high == 30 and cfg.conf_medium == 10
    assert cfg.groq_model == "openai/gpt-oss-120b"
    assert cfg.groq_fallback_model == "openai/gpt-oss-20b"


def test_config_from_env_overrides(monkeypatch):
    monkeypatch.setenv("SCOUT_MAX_API_CALLS", "3")
    monkeypatch.setenv("SCOUT_ENOUGH", "40")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    cfg = Config.from_env()
    assert cfg.max_api_calls == 3
    assert cfg.enough_postings == 40
    assert cfg.groq_model == "openai/gpt-oss-20b"


def test_config_from_env_ignores_bad_int(monkeypatch):
    monkeypatch.setenv("SCOUT_MAX_API_CALLS", "not-a-number")
    cfg = Config.from_env()
    assert cfg.max_api_calls == 8   # falls back to default
