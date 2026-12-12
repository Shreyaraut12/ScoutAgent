"""Audit the committed sample runs: every figure is recomputed from evidence.json."""

import json
import pathlib
from collections import Counter
from datetime import datetime, timedelta
from statistics import median, quantiles

import pytest

from scout.analysis.relevance import title_matches

SAMPLES = sorted(p for p in (pathlib.Path(__file__).parent.parent / "samples").iterdir()
                 if p.is_dir())
ROLES = {"clear-data-analyst-bangalore": "Data Analyst", "ambiguous-engineer-texas": "Engineer"}


def load(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


@pytest.fixture(params=SAMPLES, ids=lambda p: p.name)
def sample(request):
    folder = request.param
    brief, evidence = load(folder, "brief.json"), load(folder, "evidence.json")
    return folder.name, brief, evidence, evidence["analysis"], evidence["postings"]


def test_there_are_two_samples():
    assert [p.name for p in SAMPLES] == sorted(ROLES)


def test_population_is_unique_relevant_and_recent_when_retrieved(sample):
    name, brief, evidence, analysis, postings = sample
    ids = [p["id"] for p in postings]
    retrieved = max(datetime.fromisoformat(t) for t in evidence["data_retrieved_at"])

    assert len(ids) == len(set(ids)) == analysis["unique_postings_analysed"]
    assert all(title_matches(ROLES[name], p["title"]) for p in postings)
    for p in postings:
        age = retrieved - datetime.fromisoformat(p["created"].replace("Z", "+00:00"))
        assert age <= timedelta(days=31), p["id"]


def test_salary_figures_and_concentration(sample):
    _, brief, _, analysis, postings = sample
    paid = [p for p in postings
            if not p["salary_is_predicted"] and (p["salary_min"] or p["salary_max"])]
    values = []
    for p in paid:
        bounds = [b for b in (p["salary_min"], p["salary_max"]) if b]
        values.append(sum(bounds) / len(bounds))
    p25, _, p75 = quantiles(values, n=4, method="inclusive")
    salary = analysis["salary"]
    employer, count = Counter(p["company"] for p in paid).most_common(1)[0]

    assert (salary["median"], salary["p25"], salary["p75"]) == (median(values), p25, p75)
    assert salary["disclosed_count"] == len(values)
    assert salary["disclosure_rate"] == len(values) / len(postings)
    assert salary["top_employer_count"] == count
    currency = salary["currency"]
    sentence = (f"Median disclosed salary is {currency} {median(values):,.0f} per year (middle half "
                f"{currency} {p25:,.0f} to {currency} {p75:,.0f}), from {len(values)} of "
                f"{len(postings)} postings")
    assert sentence in brief["summary"]
    assert f"{currency} {p25:,.0f} to {currency} {p75:,.0f}" in brief["recommendations"]["salary_band"]
    if salary["concentrated"]:
        assert f"supplies {count} of these {len(values)}" in brief["summary"]


def test_skill_counts_match_their_evidence(sample):
    _, brief, _, analysis, postings = sample
    text = {p["id"]: f"{p['title']} {p['description']}".lower() for p in postings}
    read = set(analysis["processed_posting_ids"])

    assert read <= set(text) and len(read) == analysis["skills_analysed"]
    assert {s["name"]: s["count"] for s in analysis["skills"]} == {
        name: len(ids) for name, ids in analysis["skill_evidence"].items()}
    for name, ids in analysis["skill_evidence"].items():
        assert set(ids) <= read
    for skill in analysis["skills"][:5]:
        assert f"{skill['name']} ({skill['count']} of {len(read)})" in " ".join(
            i["text"] for i in brief["insights"])


def test_employers_age_and_outlook(sample):
    _, brief, _, analysis, postings = sample
    companies = Counter(p["company"] for p in postings if p["company"])

    for entry in analysis["top_employers"]:
        assert companies[entry["name"]] == entry["count"]
    assert f"{analysis['baseline_matches']} search matches" in brief["hiring_outlook"]["reason"]
    assert f"median age of {len(postings)} analysed postings is " \
           f"{analysis['recency_days_median']:g} days" in brief["hiring_outlook"]["reason"]
    assert "candidate supply is unknown" in brief["hiring_outlook"]["basis"]
    for insight in brief["insights"]:
        assert insight["n_postings"] == len(insight["evidence_ids"])
        assert set(insight["evidence_ids"]) <= {p["id"] for p in postings}
