# PROGRESS — development handover

_Last updated: after Module 4 (committed locally, not pushed). Next: Module 5. Keep current after each major module._

## Current status
Feasibility done; data/config/LLM foundation, Adzuna tool and analysis functions built and tested. No end-to-end graph yet.

## Completed modules & tests
- **Feasibility spike** (`spikes/feasibility.py`, throwaway) — all 8 checks PASS. Adzuna + Groq verified.
- **Module 1 — `scout/state.py`** — Pydantic models + `ScoutState` TypedDict. Refined: optional essentials + `missing_essentials()`, no silent `"gb"`, conservative salary-predicted flag.
- **Module 2a — `scout/config.py`** — `Config` dataclass + `from_env()` (configurable budgets/thresholds).
- **Module 2b — `scout/llm.py`** — `make_llm()` (Groq primary/fallback) + `safe_structured_invoke()` (fallback-on-malformed → None, never fabricates).
- **Module 3 — `scout/tools/adzuna.py`** — `AdzunaClient` (behind `JobSearchProvider` protocol) + `make_search_jobs_tool()`; disk cache `.cache/adzuna/`, per-run and cross-run budgets, one retry, sanitized responses.
- **Module 4 — `scout/analysis/*`** — `dedup`, `relevance`, `salary`, `skills`, `confidence`, `demand` (employers, recency), `outlook`. Pure Python.
- **Tests: 97 passing** (`pytest tests/ -q`), all offline (no API/quota used).

## Approved architecture (see docs/DESIGN.md for full ADRs)
Single LangGraph `StateGraph`; deterministic graph + LLM-in-nodes; Python owns all math; HITL via
`interrupt()`/`Command(resume=...)` + `MemorySaver`; model-driven Adzuna fetch bounded by graph;
per-metric confidence; demand-side-only outlook; CLI-first (UI/deploy gated, last).

## Remaining tasks (priority order)
1. **Module 5 — nodes** — intake, clarify+revalidate, stop_gracefully, plan, fetch, broaden, analyse, write.
2. **Module 6 — `scout/graph.py`** — wire StateGraph, 2 conditional edges, interrupt, MemorySaver.
3. **Module 7 — `scout/cli.py`** — entry; load `.env`; pause/resume loop.
4. End-to-end: clear ("Data Analyst, Bangalore") + ambiguous ("Engineer, Texas") → 2 runs in `samples/`.
5. Edge-case hardening (>200 batch, niche, vague answer, 429/timeout, empty).
6. README + 1-page write-up (from DESIGN) + demo recording.
7. (Gated, optional) Streamlit pause UI → deploy.

## Known limitations / open issues
- Adzuna account PENDING ACTIVATION; only 25 test calls total.
- Groq lists no llama-3.3; using `openai/gpt-oss-120b` (must stay pinned via `GROQ_MODEL`; models can be renamed).
- Structured-output verified for compatibility, not reliability-at-scale (handled by fallback + retries).
- Salary assumed annual/local currency (verified from sample data; documented).
- `MemorySaver` is in-process (not durable across restarts) — acceptable, noted in write-up.

## Adzuna call usage
**2 live calls used (of 25).** ~23 remaining at Adzuna; the client stops at `max_total_api_calls`=20 (18 more), counted in `.cache/adzuna/usage.json` (deleting it resets the count).
Already cached (free): `data analyst`/`Bangalore`/`in` and `engineer`/`Texas`/`us`, 50 postings each, with no `max_days_old`.

## Module 3 notes for later modules
- **Fetch node must check the model's `where`/`country` against the approved plan** — the tool accepts whatever non-blank location it is given (ADR-8).
- `message.artifact` is a `SearchResult` (postings, match_count, from_cache, api_calls, error); the model sees only a one-line summary.
- Cache key includes `max_days_old`: leave it unset on the first search to reuse the cached samples.
- Use one `AdzunaClient` per run; add its `calls_made` to state `api_calls_made`.
- Descriptions are Adzuna snippets (truncated), so skill counts will be a lower bound.
- `utm_*` params are stripped from `redirect_url` (they carry the app id). Old `spikes/_out/` files still contain it: keep them uncommitted.

## Module 4 notes for Module 5
- Order: `dedupe` → `filter_relevant(postings, role, title_variants)` → `salary_stats(kept, currency)`; add the dropped count to `dropped_irrelevant`. Currency must be set from the country (INR, USD, ...).
- Relevance is strict: all role/variant words in the title, all location parts in the posting's places. Regions Adzuna does not name (e.g. "Delhi NCR") match nothing: report that, never widen.
- `Posting.location_area` added (US locations often omit the state). `salary_is_predicted` now defaults to True (unknown source).
- `HiringOutlook.label` is `None` when there is no evidence: render as "not available". Confidence is capped at Medium.
- Outlook thresholds (100 / 1000 matches, 14 days) are judgement calls, env-configurable; state them in the write-up. Pass `query_match_counts` with the original query first.
- `merge_skills` / `skill_evidence` take `(posting_id, skills)` pairs plus the analysed ids.
- Cached India sample is old (median posting age 442 days on 2026-12-12): surface posting age in run notes.

## Exact next task
Implement the nodes (DESIGN §4): intake, clarify + revalidate, stop_gracefully, plan, fetch, broaden,
analyse, write — with a mocked LLM and cached/mocked fetch in tests.
