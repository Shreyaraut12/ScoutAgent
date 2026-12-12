"""Pure-Python market analysis. Inline synthetic data; no network, no LLM."""

from datetime import datetime, timezone

import pytest

from scout.analysis.confidence import confidence
from scout.analysis.dedup import dedupe
from scout.analysis.demand import recency_days_median, top_employers
from scout.analysis.outlook import outlook
from scout.analysis.relevance import filter_relevant
from scout.analysis.salary import salary_stats
from scout.analysis.skills import merge_skills, skill_evidence
from scout.config import Config
from scout.state import Analysis, Confidence, Outlook, Posting, RoleQuery


def post(id="1", title="Data Analyst", **kw):
    return Posting(id=id, title=title, **kw)


def paid(id, lo, hi=None, predicted=False):
    return post(id, salary_min=lo, salary_max=hi, salary_is_predicted=predicted)


BANGALORE = {"location": "Bangalore, Karnataka", "location_area": ["India", "Karnataka", "Bangalore"]}
AUSTIN = {"location": "Austin, Travis County", "location_area": ["US", "Texas", "Travis County", "Austin"]}


def query(role="Data Analyst", location="Bangalore", country="in"):
    return RoleQuery(role=role, location=location, country=country)


# ── dedup ────────────────────────────────────────────────────────────────────
def test_dedupe_by_id_only_and_across_batches():
    first, seen = dedupe([post("1"), post("1"), post("2")])
    second, seen = dedupe([post("2"), post("3")], seen)

    assert [p.id for p in first] == ["1", "2"]  # same title, different id: both kept
    assert [p.id for p in second] == ["3"]
    assert seen == {"1", "2", "3"}


def test_dedupe_does_not_mutate_the_callers_set_and_drops_blank_ids():
    seen = {"1"}
    unique, updated = dedupe([post(""), post("2")], seen)

    assert [p.id for p in unique] == ["2"]
    assert seen == {"1"} and updated == {"1", "2"}


# ── relevance: role ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "title,keep",
    [
        ("Data Analyst", True),
        ("Senior Data Analyst - Marketing", True),
        ("Analyst - Data", True),
        ("Analyst, Data Operations", False),
        ("Data Engineer", False),
        ("Business Analyst", False),
        ("Database Analyst", False),
    ],
)
def test_title_must_name_the_role_as_a_phrase(title, keep):
    kept, dropped = filter_relevant([post(title=title, **BANGALORE)], query())

    assert (len(kept), dropped) == ((1, 0) if keep else (0, 1))


def test_seniority_in_the_role_does_not_narrow_the_match():
    kept, _ = filter_relevant([post(**BANGALORE)], query(role="Senior Data Analysts"))

    assert len(kept) == 1


def test_planned_title_variants_also_count_as_the_role():
    p = post(title="Business Intelligence Analyst", **BANGALORE)

    assert filter_relevant([p], query())[1] == 1
    assert filter_relevant([p], query(), ["Business Intelligence Analyst"])[1] == 0


# ── relevance: location ──────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "location,country,keep",
    [
        ("Texas", "us", True),       # state appears only in the area list
        ("Austin, TX", "us", True),
        ("Austin, Texas", "us", True),
        ("United States", "us", True),
        ("Dallas", "us", False),
        ("Austin, California", "us", False),
    ],
)
def test_location_is_checked_against_the_full_area(location, country, keep):
    kept, _ = filter_relevant(
        [post(title="Engineer", **AUSTIN)], query("Engineer", location, country)
    )

    assert bool(kept) is keep


def test_city_spelling_aliases_match():
    kept, _ = filter_relevant([post(**BANGALORE)], query(location="Bengaluru, India"))

    assert len(kept) == 1


def test_posting_with_no_location_is_not_assumed_to_match():
    assert filter_relevant([post()], query())[1] == 1


@pytest.mark.parametrize("bad", [RoleQuery(location="Texas"), RoleQuery(role="Engineer")])
def test_relevance_refuses_an_incomplete_request(bad):
    with pytest.raises(ValueError):
        filter_relevant([post()], bad)


# ── salary ───────────────────────────────────────────────────────────────────
def test_median_and_quartiles_use_range_midpoints():
    stats = salary_stats([paid("1", 10, 20), paid("2", 20, 30), paid("3", 30, 40)], "INR")

    assert (stats.p25, stats.median, stats.p75) == (20, 25, 30)
    assert (stats.disclosed_count, stats.disclosure_rate, stats.currency) == (3, 1.0, "INR")


def test_predicted_and_unknown_source_salaries_are_excluded():
    unknown = Posting.from_adzuna({"id": "3", "title": "x", "salary_min": 999})  # no flag
    unflagged = Posting(id="4", title="x", salary_min=999)  # built without saying
    stats = salary_stats(
        [paid("1", 100, 100), paid("2", 999, 999, predicted=True), unknown, unflagged], "USD"
    )

    assert stats.median == 100
    assert stats.disclosed_count == 1
    assert stats.predicted_excluded == 3
    assert stats.disclosure_rate == 0.25


def test_low_disclosed_salaries_are_kept():
    stats = salary_stats([paid("1", 1, 1), paid("2", 1_000_000, 1_000_000)], "INR")

    assert stats.disclosed_count == 2
    assert stats.median == 500_000.5


def test_zero_bound_means_not_stated_not_a_salary_of_zero():
    stats = salary_stats([paid("1", 0, 1500), paid("2", 700, None)], "INR")

    assert stats.median == 1100
    assert stats.single_bound_count == 2


def test_no_disclosed_salary_gives_no_numbers():
    stats = salary_stats([post("1"), paid("2", 0, 0)], "INR")

    assert (stats.median, stats.p25, stats.p75) == (None, None, None)
    assert (stats.disclosed_count, stats.disclosure_rate) == (0, 0.0)
    assert salary_stats([], "INR").disclosure_rate == 0.0


def test_one_salary_gives_a_median_but_no_quartiles():
    stats = salary_stats([paid("1", 50, 50)], "INR")

    assert (stats.median, stats.p25, stats.p75) == (50, None, None)


# ── skills ───────────────────────────────────────────────────────────────────
def test_skills_are_normalised_and_counted_once_per_posting():
    extractions = [
        ("1", ["SQL", "sql ", "Postgres", "PostgreSQL"]),
        ("1", ["SQL"]),  # same posting seen in a second batch
        ("2", ["postgresql", "Python"]),
    ]
    counts = merge_skills(extractions, known_ids={"1", "2"})

    assert [(c.name, c.count) for c in counts] == [("postgresql", 2), ("python", 1), ("sql", 1)]
    assert skill_evidence(extractions, known_ids={"1", "2"})["postgresql"] == ["1", "2"]


def test_skills_for_unknown_posting_ids_are_ignored():
    assert merge_skills([("made-up", ["sql"]), ("1", [" "])], known_ids={"1"}) == []


# ── confidence ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "n,label",
    [(0, Confidence.LOW), (9, Confidence.LOW), (10, Confidence.MEDIUM),
     (29, Confidence.MEDIUM), (30, Confidence.HIGH)],
)
def test_confidence_thresholds(n, label):
    assert confidence(n, Config()) == label


# ── demand ───────────────────────────────────────────────────────────────────
def test_top_employers_merge_case_and_skip_unnamed():
    postings = [post("1", company="Acme"), post("2", company="ACME "), post("3"),
                post("4", company="Beta")]

    assert [(e.name, e.count) for e in top_employers(postings)] == [("Acme", 2), ("Beta", 1)]


def test_recency_median_ignores_missing_or_bad_dates():
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    postings = [post("1", created="2026-12-01T00:00:00Z"), post("2", created="2026-12-07T00:00:00Z"),
                post("3", created="soon"), post("4")]

    assert recency_days_median(postings, now) == 7
    assert recency_days_median([post()], now) is None


# ── outlook ──────────────────────────────────────────────────────────────────
def analysis(matches, age, n=50):
    return Analysis(
        unique_postings_analysed=n, recency_days_median=age,
        query_match_counts={"data analyst": matches} if matches is not None else {},
        baseline_query="data analyst", baseline_matches=matches,
    )


@pytest.mark.parametrize(
    "matches,age,label",
    [
        (50, 5, Outlook.FAVOURABLE),
        (500, 60, Outlook.FAVOURABLE),
        (500, 5, Outlook.COMPETITIVE),
        (5000, 60, Outlook.COMPETITIVE),
        (5000, 5, Outlook.HARD_TO_FILL),
        (5000, None, Outlook.COMPETITIVE),
    ],
)
def test_outlook_labels_from_demand_signals(matches, age, label):
    assert outlook(analysis(matches, age), Config()).label == label


def test_outlook_always_says_candidate_supply_is_unknown_and_never_claims_high():
    result = outlook(analysis(5000, 5), Config())

    assert "candidate supply is unknown" in result.basis
    assert result.confidence == Confidence.MEDIUM


def test_outlook_uses_the_baseline_query_and_never_sums_queries():
    a = analysis(60, 60)
    a.query_match_counts = {"analyst": 9000, "data analyst": 60}  # order is irrelevant
    result = outlook(a, Config())

    assert result.label == Outlook.FAVOURABLE
    assert "60" in result.reason and "9060" not in result.reason


@pytest.mark.parametrize("empty", [analysis(5000, 5, n=0), analysis(None, 5)])
def test_outlook_is_not_available_without_evidence(empty):
    result = outlook(empty, Config())

    assert result.label is None
    assert result.confidence == Confidence.LOW
    assert "not available" in result.reason
