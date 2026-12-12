"""Contract tests for scout.state — the data models and their validation."""

import pytest
from pydantic import ValidationError

from scout.state import (
    Analysis,
    Confidence,
    HiringOutlook,
    Insight,
    MarketBrief,
    Outlook,
    Posting,
    Recommendation,
    RoleQuery,
    SearchPlan,
)

# A sanitized, realistic Adzuna result (employer-disclosed salary).
SAMPLE_DISCLOSED = {
    "id": "5955041425",
    "title": "Data Analyst",
    "company": {"display_name": "Acme Analytics"},
    "location": {"display_name": "Bangalore, Karnataka", "area": ["India", "Karnataka", "Bengaluru"]},
    "description": "Work with SQL, Python and Postgres on dashboards.",
    "salary_min": 800000,
    "salary_max": 1000000,
    "salary_is_predicted": "0",
    "created": "2026-12-01T10:00:00Z",
    "redirect_url": "https://www.adzuna.in/land/ad/5955041425",
    "category": {"label": "IT Jobs", "tag": "it-jobs"},
    "contract_time": "full_time",
}

# Same shape but an Adzuna-predicted (estimated) salary.
SAMPLE_PREDICTED = {
    "id": "6000000001",
    "title": "Engineer",
    "company": {"display_name": "Globex"},
    "location": {"display_name": "Austin, Texas"},
    "salary_min": 59475.48,
    "salary_max": 59475.48,
    "salary_is_predicted": "1",
    "redirect_url": "https://www.adzuna.com/land/ad/6000000001",
    "category": {"label": "Engineering Jobs"},
}


# ── Posting.from_adzuna ──────────────────────────────────────────────────────
def test_posting_from_adzuna_disclosed():
    p = Posting.from_adzuna(SAMPLE_DISCLOSED)
    assert p.id == "5955041425"
    assert p.title == "Data Analyst"
    assert p.company == "Acme Analytics"
    assert p.location == "Bangalore, Karnataka"
    assert p.category == "IT Jobs"
    assert p.salary_min == 800000
    assert p.salary_is_predicted is False
    assert p.redirect_url.endswith("5955041425")   # evidence URL preserved


def test_posting_from_adzuna_marks_predicted():
    p = Posting.from_adzuna(SAMPLE_PREDICTED)
    assert p.salary_is_predicted is True
    assert p.company == "Globex"


def test_posting_from_adzuna_handles_missing_nested_fields():
    p = Posting.from_adzuna({"id": 42, "title": "X"})   # no company/location/category
    assert p.id == "42"            # coerced to str
    assert p.company is None
    assert p.location is None


def test_salary_flag_missing_on_salaried_posting_is_conservatively_predicted():
    # salary present but no flag -> treat as predicted (exclude from disclosed stats)
    p = Posting.from_adzuna({"id": "1", "title": "X", "salary_min": 100000})
    assert p.salary_is_predicted is True


def test_salary_flag_unexpected_value_is_conservatively_predicted():
    p = Posting.from_adzuna({"id": "1", "title": "X", "salary_min": 100000, "salary_is_predicted": "maybe"})
    assert p.salary_is_predicted is True


def test_no_salary_is_not_marked_predicted():
    p = Posting.from_adzuna({"id": "2", "title": "X"})   # no salary at all
    assert p.salary_is_predicted is False


# ── RoleQuery: incomplete-allowed + finalization check + no silent default ───
def test_rolequery_allows_incomplete_before_clarification():
    draft = RoleQuery(role="Engineer")       # must NOT raise
    assert draft.location is None
    assert draft.country is None             # no silent "gb" default


def test_rolequery_missing_essentials_flags_gaps():
    draft = RoleQuery(role="Engineer")
    assert set(draft.missing_essentials()) == {"location", "country"}
    # whitespace-only counts as missing
    assert "role" in RoleQuery(role="   ", location="Texas", country="us").missing_essentials()


def test_rolequery_complete_has_no_missing_essentials():
    q = RoleQuery(role="Data Analyst", location="Bangalore", country="in")
    assert q.missing_essentials() == []


# ── SearchPlan / Insight / MarketBrief ───────────────────────────────────────
def test_searchplan_requires_at_least_one_title_variant():
    with pytest.raises(ValidationError):
        SearchPlan(title_variants=[], location="Bangalore", country="in")


def test_confidence_rejects_invalid_label():
    Insight(text="ok", confidence=Confidence.HIGH, n_postings=30)   # ok
    with pytest.raises(ValidationError):
        Insight(text="bad", confidence="Very High", n_postings=3)


def test_insight_evidence_ids_default_empty():
    i = Insight(text="t", confidence=Confidence.LOW, n_postings=2)
    assert i.evidence_ids == []


def test_marketbrief_requires_all_five_sections():
    with pytest.raises(ValidationError):   # missing run_notes
        MarketBrief(
            summary="s",
            insights=[],
            recommendations=Recommendation(job_title="Data Analyst"),
            hiring_outlook=HiringOutlook(label=Outlook.COMPETITIVE, reason="r"),
        )


def test_enums_serialize_to_their_string_labels():
    brief = MarketBrief(
        summary="Market summary.",
        insights=[Insight(text="High demand", confidence=Confidence.HIGH, n_postings=30, evidence_ids=["1", "2"])],
        recommendations=Recommendation(job_title="Data Analyst", top_skills=["sql", "python"]),
        hiring_outlook=HiringOutlook(label=Outlook.HARD_TO_FILL, reason="scarce talent"),
        run_notes=["asked 1 question"],
    )
    data = brief.model_dump(mode="json")
    assert data["insights"][0]["confidence"] == "High"
    assert data["hiring_outlook"]["label"] == "Hard to fill"
    assert "supply not measured" in data["hiring_outlook"]["basis"]


def test_analysis_defaults_are_empty_not_none():
    a = Analysis()
    assert a.skills == [] and a.insights == [] and a.query_match_counts == {}
