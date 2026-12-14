"""
Audit the two sample runs.

The published briefs are checked against themselves on every machine. The raw
Adzuna evidence is not distributed; where a copy is present in private_evidence/
it must match the checksum in the sample's README, and every figure is
recomputed from it.
"""

import hashlib
import json
import pathlib
import re
from collections import Counter
from datetime import datetime, timedelta
from statistics import median, quantiles

import pytest

from scout.analysis.relevance import title_matches
from scout.ui.format import present

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
EVIDENCE = ROOT / "private_evidence"
ROLES = {"clear-data-analyst-bangalore": "Data Analyst",
         "ambiguous-data-engineer-pune": "Data Engineer"}
SECTIONS = ["Summary", "Insights", "Recommendations", "Hiring outlook", "Run notes"]


def read(name, file):
    return (SAMPLES / name / file).read_text(encoding="utf-8")


@pytest.fixture(params=list(ROLES))
def published(request):
    name = request.param
    return name, json.loads(read(name, "brief.json")), read(name, "brief.md")


def postings_analysed(brief):
    return int(re.match(r"(\d+) unique postings matched", brief["summary"]).group(1))


# ── what is published ────────────────────────────────────────────────────────
def test_there_are_two_samples():
    assert sorted(p.name for p in SAMPLES.iterdir() if p.is_dir()) == sorted(ROLES)


def test_no_raw_provider_evidence_is_published():
    for path in SAMPLES.rglob("*"):
        if path.is_file():
            assert "evidence" not in path.name, path
            text = path.read_text(encoding="utf-8")
            assert '"description"' not in text and '"postings": [' not in text, path


def test_each_sample_credits_the_adzuna_api(published):
    name, _, _ = published
    assert "[The Adzuna API](https://www.adzuna.co.uk/)" in read(name, "README.md")


def test_brief_has_the_five_sections_in_both_formats(published):
    _, brief, markdown = published

    assert list(brief) == ["summary", "insights", "recommendations", "hiring_outlook", "run_notes"]
    assert re.findall(r"^## (.+?)\s*$", markdown, re.M) == SECTIONS


def test_markdown_says_what_the_json_says(published):
    _, brief, markdown = published
    text = markdown.replace("\\", "")
    said = [brief["summary"], *(i["text"] for i in brief["insights"]), *brief["run_notes"],
            brief["hiring_outlook"]["reason"]]

    for sentence in said:
        # web downloads show rupees as ₹ and capitalise skill names
        assert any(s.lower() in text.lower() for s in (sentence, present(sentence))), sentence
    assert f"**{brief['hiring_outlook']['label']}**" in text


def test_the_figures_agree_with_each_other(published):
    _, brief, _ = published
    n = postings_analysed(brief)
    everything = brief["insights"][0]

    assert everything["n_postings"] == len(set(everything["evidence_ids"])) == n
    for insight in brief["insights"]:
        assert insight["n_postings"] == len(set(insight["evidence_ids"]))
        assert set(insight["evidence_ids"]) <= set(everything["evidence_ids"])
    assert f"median age of {n} analysed postings" in brief["hiring_outlook"]["reason"]

    searched = next(n_ for n_ in brief["run_notes"] if n_.startswith("Searched "))
    returned, relevant, other, outside = map(int, re.search(
        r"(\d+) returned, (\d+) new relevant, (\d+) irrelevant, (\d+) outside", searched).groups())
    assert returned == relevant + other + outside and relevant == n

    paid, total, share = map(int, re.search(
        r"from (\d+) of (\d+) postings \((\d+)% disclose pay\)", brief["summary"]).groups())
    assert total == n and share == round(100 * paid / total)
    assert "Candidate supply is unknown" in brief["summary"]


def test_the_clear_run_asked_nothing():
    brief = json.loads(read("clear-data-analyst-bangalore", "brief.json"))
    assert not any(n.startswith("Asked: ") for n in brief["run_notes"])


def test_the_ambiguous_run_records_its_question_and_answer():
    brief = json.loads(read("ambiguous-data-engineer-pune", "brief.json"))
    about = read("ambiguous-data-engineer-pune", "README.md")
    (note,) = [n for n in brief["run_notes"] if n.startswith("Asked: ")]
    question, answer = note.removeprefix("Asked: ").split(" Answered: ")

    assert "Pune and Bangalore" in question and answer == "Pune"
    assert question in about and f"`{answer}`" in about
    assert "`Data Engineer in Pune or Bangalore`" in about
    assert brief["recommendations"]["salary_band"] is None  # one salary is not a band


# ── recomputed from the evidence, where a private copy exists ────────────────
@pytest.fixture(params=list(ROLES))
def evidenced(request):
    name = request.param
    path = EVIDENCE / f"{name}.json"
    if not path.exists():
        pytest.skip(f"raw Adzuna evidence is not distributed (private_evidence/{name}.json)")
    evidence = json.loads(path.read_text(encoding="utf-8"))
    return name, json.loads(read(name, "brief.json")), evidence


def checksum(evidence):
    canonical = json.dumps(evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_evidence_is_the_one_the_sample_was_written_from(evidenced):
    name, brief, evidence = evidenced

    assert checksum(evidence) in read(name, "README.md")
    assert evidence["analysis"]["insights"] == brief["insights"]


def test_population_is_unique_relevant_and_recent_when_retrieved(evidenced):
    name, _, evidence = evidenced
    postings = evidence["postings"]
    ids = [p["id"] for p in postings]
    retrieved = max(datetime.fromisoformat(t) for t in evidence["data_retrieved_at"])

    assert len(ids) == len(set(ids)) == evidence["analysis"]["unique_postings_analysed"]
    assert all(title_matches(ROLES[name], p["title"]) for p in postings)
    for p in postings:
        age = retrieved - datetime.fromisoformat(p["created"].replace("Z", "+00:00"))
        assert age <= timedelta(days=31), p["id"]


def test_salary_figures_and_concentration(evidenced):
    _, brief, evidence = evidenced
    postings, salary = evidence["postings"], evidence["analysis"]["salary"]
    paid = [p for p in postings
            if not p["salary_is_predicted"] and (p["salary_min"] or p["salary_max"])]
    values = []
    for p in paid:
        bounds = [b for b in (p["salary_min"], p["salary_max"]) if b]
        values.append(sum(bounds) / len(bounds))
    currency = salary["currency"]

    assert salary["median"] == median(values)
    assert salary["disclosed_count"] == len(values)
    assert salary["disclosure_rate"] == len(values) / len(postings)
    assert salary["top_employer_count"] == Counter(p["company"] for p in paid).most_common(1)[0][1]
    assert f"Median disclosed salary is {currency} {median(values):,.0f} per year" in brief["summary"]
    assert f"from {len(values)} of {len(postings)} postings" in brief["summary"]
    if len(values) > 1:
        p25, _, p75 = quantiles(values, n=4, method="inclusive")
        assert (salary["p25"], salary["p75"]) == (p25, p75)
        assert f"{currency} {p25:,.0f} to {currency} {p75:,.0f}" in \
            brief["recommendations"]["salary_band"]
    else:
        assert salary["p25"] is salary["p75"] is None
    if salary["concentrated"]:
        assert f"supplies {salary['top_employer_count']} of these {len(values)}" in brief["summary"]


def test_skill_counts_match_their_evidence(evidenced):
    _, brief, evidence = evidenced
    analysis = evidence["analysis"]
    text = {p["id"]: f"{p['title']} {p['description']}".lower() for p in evidence["postings"]}
    read_ids = set(analysis["processed_posting_ids"])

    assert read_ids <= set(text) and len(read_ids) == analysis["skills_analysed"]
    assert {s["name"]: s["count"] for s in analysis["skills"]} == {
        name: len(ids) for name, ids in analysis["skill_evidence"].items()}
    for name, ids in analysis["skill_evidence"].items():
        assert set(ids) <= read_ids and all(name in text[i] for i in ids), name
    for skill in analysis["skills"][:5]:
        assert f"{skill['name']} ({skill['count']} of {len(read_ids)})" in " ".join(
            i["text"] for i in brief["insights"])


def test_employers_age_and_outlook(evidenced):
    _, brief, evidence = evidenced
    analysis, postings = evidence["analysis"], evidence["postings"]
    companies = Counter(p["company"] for p in postings if p["company"])

    for entry in analysis["top_employers"]:
        assert companies[entry["name"]] == entry["count"]
    assert f"{analysis['baseline_matches']} search matches" in brief["hiring_outlook"]["reason"]
    assert f"median age of {len(postings)} analysed postings is " \
           f"{analysis['recency_days_median']:g} days" in brief["hiring_outlook"]["reason"]
    assert "candidate supply is unknown" in brief["hiring_outlook"]["basis"]
