"""
THROWAWAY FEASIBILITY SPIKE  —  for local experimentation only.

Purpose: answer the risky unknowns before we design the real agent, using the
SMALLEST possible number of live calls. It is NOT the application.

Hard constraints honored here:
  * At most 4 live Adzuna calls, enforced by a counter that RAISES before a 5th.
    Responses are cached to spikes/_out/ so re-runs cost 0 Adzuna calls.
  * API keys are NEVER printed — not even in error messages (see `scrub`).
  * No loop is used to provoke a rate limit.

LLM provider: Groq (free tier). Isolated in make_llm() so swapping is trivial.

Run with the 3.12 venv interpreter:
    ./.venv/Scripts/python.exe spikes/feasibility.py
"""

from __future__ import annotations
import json
import math
import os
import pathlib
import sys

# --- paths -------------------------------------------------------------------
ROOT = pathlib.Path(__file__).resolve().parent.parent  # project root
OUT = ROOT / "spikes" / "_out"
OUT.mkdir(parents=True, exist_ok=True)

# --- load .env ---------------------------------------------------------------
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")                 # primary LLM provider
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
_RESOLVED_MODEL = GROQ_MODEL  # may be replaced by pick_groq_model()

# Any string that might contain a secret is passed through this before printing.
_SECRETS = [s for s in (ADZUNA_APP_ID, ADZUNA_APP_KEY, GROQ_API_KEY) if s]


def scrub(text) -> str:
    """Replace any secret value with *** so keys never reach stdout/logs."""
    out = str(text)
    for s in _SECRETS:
        out = out.replace(s, "***")
    return out


def check_keys() -> bool:
    print("== Key presence (masked) ==")
    ok = True
    for name, val in [
        ("ADZUNA_APP_ID", ADZUNA_APP_ID),
        ("ADZUNA_APP_KEY", ADZUNA_APP_KEY),
        ("GROQ_API_KEY", GROQ_API_KEY),
    ]:
        if not val:
            ok = False
        print(f"  {name}: {'set' if val else 'MISSING'}")
    return ok


def make_llm(temperature: float = 0):
    """Primary LLM = Groq (free tier). The ONE place providers are chosen."""
    from langchain_groq import ChatGroq
    return ChatGroq(model=_RESOLVED_MODEL, temperature=temperature)


def pick_groq_model() -> str:
    """Resolve a currently-available Groq model (ids change over time)."""
    import requests
    try:
        r = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            timeout=15,
        )
        ids = [m["id"] for m in r.json().get("data", [])]
    except Exception as e:
        print(f"  (could not list Groq models: {type(e).__name__}) — using default")
        return GROQ_MODEL
    print(f"  Groq models available: {', '.join(sorted(ids))}")
    if GROQ_MODEL in ids:
        return GROQ_MODEL
    prefs = [i for i in ids if "llama" in i and ("versatile" in i or "70b" in i)]
    chosen = prefs[0] if prefs else (ids[0] if ids else GROQ_MODEL)
    print(f"  (default '{GROQ_MODEL}' unavailable -> using '{chosen}')")
    return chosen


# --- bounded Adzuna client ---------------------------------------------------
import requests

MAX_ADZUNA_CALLS = 4
_adzuna_calls = 0


def adzuna_search(country: str, what: str, where: str, page: int = 1, rpp: int = 50) -> dict:
    """One Adzuna search. Caches responses; counts & caps genuine live calls;
    never leaks keys on error. Returns parsed JSON (or {})."""
    global _adzuna_calls
    slug = "".join(c if c.isalnum() else "_" for c in what.lower())[:30]
    cache = OUT / f"adzuna_{country}_{slug}_p{page}.json"

    # Prefer a cached response — protects the 25-call Adzuna budget on re-runs.
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf-8"))
        print(f"  [cache] {country} '{what}' @ '{where}' -> count={data.get('count')}, "
              f"{len(data.get('results', []))} rows (0 live calls, reused {cache.name})")
        return data

    if _adzuna_calls >= MAX_ADZUNA_CALLS:
        raise RuntimeError(f"Adzuna call budget ({MAX_ADZUNA_CALLS}) reached — refusing further live calls.")
    _adzuna_calls += 1
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
    params = {
        "app_id": ADZUNA_APP_ID,
        "app_key": ADZUNA_APP_KEY,
        "results_per_page": rpp,
        "what": what,
        "where": where,
    }
    try:
        resp = requests.get(url, params=params, timeout=20)
    except requests.RequestException as e:
        print(f"  [live call {_adzuna_calls}] network error: {type(e).__name__}: {scrub(e)}")
        return {}
    if resp.status_code != 200:
        print(f"  [live call {_adzuna_calls}] HTTP {resp.status_code}: {scrub(resp.text[:300])}")
        return {}
    data = resp.json()
    cache.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"  [live call {_adzuna_calls}] {country} '{what}' @ '{where}' -> HTTP 200, "
          f"count={data.get('count')}, got {len(data.get('results', []))} rows, cached -> {cache.name}")
    return data


# --- salary / field helpers (pure, offline) ----------------------------------
def inspect_fields(results: list[dict]) -> None:
    if not results:
        print("  (no results to inspect)")
        return
    r0 = results[0]
    print("  Top-level fields on a posting:")
    for k in sorted(r0.keys()):
        print(f"    - {k}: {type(r0[k]).__name__}")
    print(f"  Sample id={r0.get('id')!r} title={scrub(str(r0.get('title')))[:60]!r}")


def salary_stats(results: list[dict], label: str) -> None:
    n = len(results)
    if n == 0:
        print(f"  {label}: no postings")
        return
    with_min = sum(1 for r in results if r.get("salary_min"))
    with_max = sum(1 for r in results if r.get("salary_max"))
    predicted = sum(1 for r in results if str(r.get("salary_is_predicted")) == "1")
    print(f"  {label}: n={n} | salary_min present={with_min} ({with_min*100//n}%) | "
          f"salary_max present={with_max} ({with_max*100//n}%) | "
          f"Adzuna-predicted flag set={predicted} ({predicted*100//n}%)")


# --- experiments -------------------------------------------------------------
def main() -> int:
    results_summary: dict[str, str] = {}

    if not check_keys():
        print("\nABORT: fill .env (need ADZUNA_APP_ID, ADZUNA_APP_KEY, GROQ_API_KEY).")
        return 1

    # ---- Adzuna live call 1: clear request (India) ----
    print("\n== Exp 1a: Adzuna auth + coverage — India ==")
    in_data = adzuna_search("in", "data analyst", "Bangalore")
    results_summary["Adzuna IN coverage"] = "PASS" if in_data.get("results") else "FAIL"

    # ---- Adzuna live call 2: ambiguous-ish request (US) ----
    print("\n== Exp 1b: Adzuna auth + coverage — US ==")
    us_data = adzuna_search("us", "engineer", "Texas")
    results_summary["Adzuna US coverage"] = "PASS" if us_data.get("results") else "FAIL"

    in_results = in_data.get("results", [])
    us_results = us_data.get("results", [])

    # ---- Exp 2: field shape (offline) ----
    print("\n== Exp 2: Posting field shape (offline, reuses call 1) ==")
    inspect_fields(in_results)
    results_summary["Field shape captured"] = "PASS" if in_results else "FAIL"

    # ---- Exp 3: salary disclosure (offline) ----
    print("\n== Exp 3: Salary disclosure rate (offline) ==")
    salary_stats(in_results, "India/data analyst")
    salary_stats(us_results, "US/engineer")
    results_summary["Salary rate measured"] = "PASS" if (in_results or us_results) else "FAIL"

    # ---- Exp 4: pagination inferred (no extra call) ----
    print("\n== Exp 4: Pagination (inferred, no extra call) ==")
    count = in_data.get("count") or 0
    pages = math.ceil(count / 50) if count else 0
    print(f"  India count={count}, results_per_page=50 -> ~{pages} pages. "
          f"(page param lives in the URL path /search/<page>)")
    results_summary["Pagination model"] = "PASS" if count else "FAIL"

    # ---- resolve a live Groq model once ----
    print("\n== Groq model resolution ==")
    global _RESOLVED_MODEL
    _RESOLVED_MODEL = pick_groq_model()
    print(f"  Using model: {_RESOLVED_MODEL}")

    # ---- Exp 5: LLM tool calling ----
    print("\n== Exp 5: LLM tool calling (Groq) ==")
    try:
        from langchain_core.tools import tool

        @tool
        def add(a: int, b: int) -> int:
            """Add two integers."""
            return a + b

        msg = make_llm().bind_tools([add]).invoke("What is 21 plus 21? Use the add tool.")
        calls = getattr(msg, "tool_calls", []) or []
        print(f"  tool_calls returned: {calls}")
        ok5 = bool(calls) and calls[0]["name"] == "add"
        results_summary["LLM tool calling"] = "PASS" if ok5 else "FAIL"
    except Exception as e:
        print(f"  ERROR: {type(e).__name__}: {scrub(e)}")
        results_summary["LLM tool calling"] = "FAIL"

    # ---- Exp 6: structured output (compatibility, not reliability) ----
    print("\n== Exp 6: Structured output via Pydantic (compatibility only) ==")
    try:
        from pydantic import BaseModel, Field

        class Role(BaseModel):
            """A parsed hiring role."""
            title: str = Field(description="normalized job title")
            seniority: str | None = Field(default=None, description="e.g. senior, junior")
            location: str | None = None

        parsed = make_llm().with_structured_output(Role).invoke(
            "Parse this hiring request: 'Senior backend engineer in Berlin, remote ok'"
        )
        print(f"  parsed -> {parsed!r}")
        ok6 = isinstance(parsed, Role) and bool(parsed.title)
        results_summary["Structured output (compat)"] = "PASS" if ok6 else "FAIL"
    except Exception as e:
        print(f"  ERROR: {type(e).__name__}: {scrub(e)}")
        results_summary["Structured output (compat)"] = "FAIL"

    # ---- Exp 7: integration — model DRIVES the real Adzuna tool (cache-backed) ----
    print("\n== Exp 7: Model drives the real Adzuna tool ==")
    try:
        from langchain_core.tools import tool

        @tool
        def search_jobs(what: str, where: str, country: str = "in") -> str:
            """Search real job postings. `country` is an Adzuna 2-letter code (in, us, gb...)."""
            data = adzuna_search(country, what, where)  # cache-backed: 0 live calls
            return f"count={data.get('count')}, returned={len(data.get('results', []))}"

        ai = make_llm().bind_tools([search_jobs]).invoke(
            "Find data analyst jobs in Bangalore, India. Call the search_jobs tool."
        )
        tcs = getattr(ai, "tool_calls", []) or []
        print(f"  model proposed tool_calls: {tcs}")
        if tcs and tcs[0]["name"] == "search_jobs":
            result = search_jobs.invoke(tcs[0]["args"])
            print(f"  tool result: {result}")
            results_summary["Model-driven tool call"] = "PASS"
        else:
            results_summary["Model-driven tool call"] = "FAIL"
    except Exception as e:
        print(f"  ERROR: {type(e).__name__}: {scrub(e)}")
        results_summary["Model-driven tool call"] = "FAIL"

    # ---- summary ----
    print("\n" + "=" * 60)
    print("FEASIBILITY SUMMARY")
    print("=" * 60)
    for k, v in results_summary.items():
        print(f"  [{'PASS' if v == 'PASS' else 'FAIL'}] {k}")
    print(f"\n  Live Adzuna calls used: {_adzuna_calls} / {MAX_ADZUNA_CALLS} (budget)")
    print(f"  LLM model: {_RESOLVED_MODEL}")
    print(f"  Cached responses in: {OUT}")

    findings = OUT / "findings.md"
    lines = ["# Feasibility findings\n",
             f"Adzuna calls used: {_adzuna_calls}/{MAX_ADZUNA_CALLS}",
             f"LLM model: {_RESOLVED_MODEL}\n"]
    lines += [f"- {'PASS' if v == 'PASS' else 'FAIL'} {k}" for k, v in results_summary.items()]
    findings.write_text("\n".join(lines), encoding="utf-8")
    print(f"  Findings written to: {findings}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
