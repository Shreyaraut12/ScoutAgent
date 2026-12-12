# PROGRESS — development handover

_Last updated: after final verification: core frozen (committed locally, not pushed). Next: write-up + demo. Keep current after each major module._

## Current status
Feasibility done; data/config/LLM foundation, Adzuna tool, analysis, nodes and graph built and tested. The graph runs end to end; the CLI works end to end.

## Completed modules & tests
- **Feasibility spike** — all 8 checks passed (Adzuna + Groq); the script has since been removed.
- **Module 1 — `scout/state.py`** — Pydantic models + `ScoutState` TypedDict. Refined: optional essentials + `missing_essentials()`, no silent `"gb"`, conservative salary-predicted flag.
- **Module 2a — `scout/config.py`** — `Config` dataclass + `from_env()` (configurable budgets/thresholds).
- **Module 2b — `scout/llm.py`** — `make_llm()` (Groq primary/fallback) + `safe_structured_invoke()` (fallback-on-malformed → None, never fabricates).
- **Module 3 — `scout/tools/adzuna.py`** — `AdzunaClient` (behind `JobSearchProvider` protocol) + `make_search_jobs_tool()`; disk cache `.cache/adzuna/`, per-run and cross-run budgets, one retry, sanitized responses.
- **Module 4 — `scout/analysis/*`** — `dedup`, `relevance`, `salary`, `skills`, `confidence`, `demand` (employers, recency), `outlook`. Pure Python.
- **Module 5 — `scout/nodes/*`** — intake, clarify + revalidate, plan, fetch (model tool call), broaden, analyse, write + stop_gracefully + `render_markdown`.
- **Module 6 — `scout/graph.py`** — typed StateGraph, conditional edges, `interrupt()`/`Command(resume=)`, `MemorySaver`; `start` / `resume` / `pending_questions` / `new_thread_id`.
- **CLI — `scout/cli.py`** (Module 7 in DESIGN §9 order) — pause/resume on one thread; writes `reports/<thread>/brief.json`, `brief.md`, `evidence.json` (gitignored); `--cached-only`, `--answer`.
- **Hardening** — exact/multiple locations (`analysis/geography.py`), posting-date range and date broadening (`analysis/dates.py`), Python-written summary, stricter skills, retry before fallback.
- **Tests: 240 passing** (`pytest tests/ -q`), all offline (scripted LLM, fake HTTP).
- **CLI demo (real Groq, real Adzuna data, 2026-12-12):** clear: 50 postings ≤30 days old, 6 disclose pay, 9 LLM calls. Ambiguous: 2 pauses, 44 postings, 14 LLM calls. Reports in `reports/` (gitignored), recomputed from `evidence.json` and matching.

## Approved architecture (see docs/DESIGN.md for full ADRs)
Single LangGraph `StateGraph`; deterministic graph + LLM-in-nodes; Python owns all math; HITL via
`interrupt()`/`Command(resume=...)` + `MemorySaver`; model-driven Adzuna fetch bounded by graph;
per-metric confidence; demand-side-only outlook; CLI-first (UI/deploy gated, last).

## Remaining tasks (priority order)
1. Save the 2 sample runs in `samples/` (decide on a live "Software Engineer, Texas" call first).
2. Edge-case hardening (>200 batch, niche role, country-wide search).
3. README + 1-page write-up (from DESIGN) + demo recording.
4. (Gated, not started) Streamlit pause UI → deploy.

## Known limitations / open issues
- Adzuna account PENDING ACTIVATION; only 25 test calls total.
- Groq lists no llama-3.3; using `openai/gpt-oss-120b` (must stay pinned via `GROQ_MODEL`; models can be renamed).
- Structured-output verified for compatibility, not reliability-at-scale (handled by fallback + retries).
- Salary assumed annual/local currency (verified from sample data; documented).
- `MemorySaver` is in-process (not durable across restarts) — acceptable, noted in write-up.

## Adzuna call usage
**4 live calls used (of 25).** ~21 remaining; the client stops at `max_total_api_calls`=20 (16 more), counted in `.cache/adzuna/usage.json`.
Cached (free) with the 30-day filter: `data analyst`/`Bangalore`/`in` and `engineer`/`Texas`/`us`, page 1.

## Module 3 notes for later modules
- **Fetch node must check the model's `where`/`country` against the approved plan** — the tool accepts whatever non-blank location it is given (ADR-8).
- `message.artifact` is a `SearchResult` (postings, match_count, from_cache, api_calls, error); the model sees only a one-line summary.
- Cache key includes `max_days_old`: leave it unset on the first search to reuse the cached samples.
- Use one `AdzunaClient` per run; add its `calls_made` to state `api_calls_made`.
- Descriptions are Adzuna snippets (truncated), so skill counts will be a lower bound.
- `utm_*` params are stripped from `redirect_url` (they carry the app id). Old `spikes/_out/` files still contain it: keep them uncommitted.

## Final verification (done)
- Batching: all of 230 postings read and merged (faked model).
- Budget exhaustion: stops or reports with the gap stated; never asks what it cannot process.
- Unclear locations are asked about; every Summary says candidate supply is unknown.
- `README.md`, `samples/` (2 genuine runs), fresh install from `requirements.txt` (240 passing).

## Behaviour to include in the write-up
- Intake discards any role or location the user did not type; unsure readings are asked about.
- Clarification: at most 2 asks, then an honest stop or a search with a note (broad role).
- Tool calls outside the approved title/location/country are replaced with the approved values.
- Broadening (max 2): another title or next page, then a wider date range (30 → 90 → 180 days).
- Summary numbers are Python's. The model's interpretation is optional, labelled, and often absent.
- LLM budget 16 per run; SDK retries off; Groq free tier is 8,000 tokens/minute.

## Known quality gaps
- Skill counts are very low (~500-character snippets).
- Back-to-back runs can hit the token limit and read only part of the postings (disclosed).
- Location parsing has no gazetteer; "Delhi NCR" matches nothing; "Trinidad and Tobago" reads as two.
- Over 200 postings and country-wide searches are untested against live services.
- `--help` needs `GROQ_API_KEY` set. A paused run cannot be resumed after the program exits.
- `spikes/_out/` (gitignored, contains the app ID) is still on disk and can be deleted.

## Exact next task
One-page write-up and demo recording. Streamlit is optional and not started.
