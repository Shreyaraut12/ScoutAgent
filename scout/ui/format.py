"""
Presentation only: how report text reads on screen and in the Markdown download.
Nothing here computes or changes a number; the JSON downloads stay as produced.
"""

from __future__ import annotations

import re

_INR = re.compile(r"\bINR (\d{1,3}(?:,\d{3})+|\d+)")
_ONE = r"(?<![\d,.])1 "

SKILL_NAMES = {
    **{w.lower(): w for w in (
        "SQL", "MySQL", "NoSQL", "PostgreSQL", "AWS", "GCP", "Azure", "Python", "Java",
        "JavaScript", "TypeScript", "Scala", "Spark", "PySpark", "Hadoop", "Kafka", "Airflow",
        "Databricks", "Snowflake", "BigQuery", "Redshift", "Docker", "Kubernetes", "Terraform",
        "Git", "Linux", "Excel", "Tableau", "DevOps", "SAP", "ETL", "ELT", "AI", "ML", "BI",
        "NLP", "LLM", "GenAI", "API", "APIs", "CI/CD", "R", "C++", "C#", ".NET")},
    "dbt": "dbt", "power bi": "Power BI",
}


def _indian(amount: float) -> str:
    """12,34,56,789: the last three digits, then pairs."""
    digits = f"{amount:.0f}"
    head, tail = digits[:-3], digits[-3:]
    if not head:
        return tail
    return re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head) + "," + tail


def currency(code: str, amount: float) -> str:
    return f"₹{_indian(amount)}" if code == "INR" else f"{code} {amount:,.0f}"


def plural(text: str) -> str:
    text = re.sub(_ONE + r"((?:(?:unique|new|relevant) )*)postings\b", r"1 \1posting", text)
    text = re.sub(_ONE + r"posting (outside the date range \(older or undated\)) were\b",
                  r"1 posting \1 was", text)
    text = re.sub(_ONE + r"of (\d+) postings disclose\b", r"1 of \1 postings discloses", text)
    return re.sub(_ONE + r"employers\b", "1 employer", text)


def present(text: str) -> str:
    """A sentence from the report, with local currency style and agreement."""
    return plural(_INR.sub(lambda m: currency("INR", float(m.group(1).replace(",", ""))), text))


def skill_name(name: str) -> str:
    if name.lower() in SKILL_NAMES:
        return SKILL_NAMES[name.lower()]
    words = [SKILL_NAMES.get(w.lower(), w) for w in name.split()]
    if words and words[0] == name.split()[0] and words[0].lower() not in SKILL_NAMES:
        words[0] = words[0][:1].upper() + words[0][1:]
    return " ".join(words)
