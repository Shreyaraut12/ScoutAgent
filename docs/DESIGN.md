# Talent Market Scout Agent — Design

A human-in-the-loop LangGraph agent that turns a hiring request into an evidence-backed
talent-market brief. Stack (feasibility-verified): **Python 3.12**, **LangGraph + LangChain**,
LLM = **Groq `openai/gpt-oss-120b`** (free), jobs = **Adzuna** (free, 25-call test quota → cached).

> **Beginner frame:** the "agent" is really a **flowchart the computer runs**. Each box is a
> **node** (a plain Python function). Arrows are **edges**. A few arrows are **conditional**
> (an `if/else`). The LLM is used *inside* some nodes for language judgment; all numbers are
> computed by ordinary Python so every figure is traceable.

---

## 1. High-level architecture

```
         ┌──────────┐   hiring request        ┌─────────────────────────┐
  user → │  CLI /   │ ───────────────────────▶│   LangGraph StateGraph  │
         │ Streamlit│ ◀── questions / brief ───│  (typed state + nodes)  │
         └──────────┘   resume with answers    └───────────┬─────────────┘
                                                            │ uses
                        ┌───────────────────────────────────┼───────────────────────┐
                        ▼                                    ▼                        ▼
                 ┌─────────────┐                     ┌───────────────┐        ┌──────────────┐
                 │ Groq LLM    │  (judgment only)    │ Python analysis│ (math) │ Adzuna tool  │
                 │ gpt-oss-120b│                     │ dedup/relevance│        │ + disk cache │
                 │ via LangChain│                    │ salary/skills  │        │ (quota guard)│
                 └─────────────┘                     └───────────────┘        └──────────────┘
        MemorySaver checkpointer  ← saves state so a paused run resumes on the same thread
```

**Division of labour** (the core principle):
- **LLM (Groq)** = language judgment: parse request, detect ambiguity, write clarifying questions,
  plan search terms, extract skills, write prose.
- **Python** = anything a calculator would do: dedup, relevance filter, counts, salary median/IQR,
  skill tallies, confidence, outlook. *The LLM never computes a statistic* → every number is traceable.

---

## 2. Complete LangGraph workflow

```
START → intake ─(needs_clarification?)─no─────────────────────────────┐
                        │yes                                           │
                        ▼                                              │
                    clarify ── interrupt() ──▶ user                    │
                        │     ◀── Command(resume=answers)              │
                        ▼                                              │
                   revalidate ─(resolved?)─yes──────────────────────▶ plan_search
                        │ still ambiguous                              │
             ┌──────────┴───────────┐                                 ▼
      rounds<1 → clarify      rounds used → stop_gracefully → END  fetch_postings
                                                                       │ (model-driven tool calls → dedupe → relevance filter)
                                                                       ▼
                                                             (enough unique+relevant?)
                                                   too few & retries<2 │   │ enough OR retries used up
                                                              ▼        │   ▼
                                          broaden (title/page/date range)┘  analyse (batched skills + Python stats)
                                                   → back to fetch           │
                                                                             ▼
                                                                        write_brief → END
```

**Conditional routing decisions**
1. `route_clarify`: ambiguous → `clarify`, else → `plan_search`.
2. `route_enough`: unique+relevant postings < floor **and** retries < 2 → `broaden`, else → `analyse`.

**Clarify validation loop (refinement 1):** after `resume`, a `revalidate` step re-checks the request.
If still ambiguous and `clarify_rounds < 1` → ask once more; if essential info is still unresolved
(role or location unsearchable) → `stop_gracefully` with an honest "insufficient information" brief —
**never invent a role or location.**

**Separate LLM stages (refinement from prior round):** a node either **binds tools** (`fetch_postings`)
OR requests **structured output** (`intake`, `plan_search`, `analyse`, `write_brief`) — **never both in
one call**. Mixing them is fragile; separate nodes are more reliable and easier to explain.

---

## 3. Typed state schema

`ScoutState` (a `TypedDict` — the shared "clipboard" every node reads/writes):

| Field | Type | Written by | Purpose |
|---|---|---|---|
| `raw_request` | `str` | CLI | original user text |
| `parsed` | `RoleQuery` | intake | role, location, country, seniority, remote, currency |
| `needs_clarification` | `bool` | intake / revalidate | drives `route_clarify` |
| `questions` / `answers` | `list[str]` | clarify | HITL Q&A |
| `clarify_rounds` | `int` | clarify | re-ask cap (≤1 extra) |
| `unresolved` | `bool` | revalidate | triggers `stop_gracefully` |
| `search_plan` | `SearchPlan` | plan_search | title variants, date range, target_n |
| `postings` | `list[Posting]` | fetch | **unique, relevant** postings kept |
| `seen_ids` | `set[str]` | fetch | dedupe by Adzuna `id` |
| `query_match_counts` | `dict[str,int]` | fetch | per-query Adzuna `count` (search matches, **not** market size; never summed) |
| `dropped_irrelevant` | `int` | fetch | postings removed by relevance filter (traceability) |
| `retry_count` | `int` | broaden | broaden attempts (≤2) |
| `api_calls_made` / `llm_calls_made` | `int` | fetch / all | counted against configurable budgets (retries included) |
| `from_cache` | `bool` | fetch | were postings served from cache vs live (refinement 6) |
| `analysis` | `Analysis` | analyse | demand, compensation, skills (+ per-metric confidence) |
| `brief` | `MarketBrief` | write_brief | final JSON object (5 sections) |
| `run_notes` | `list[str]` | all | questions, broadenings, assumptions, cache/live, errors |

**Pydantic models:** `RoleQuery`, `SearchPlan`, `Posting` (keeps `id` + `redirect_url` for evidence),
`SalaryStats`, `SkillCount`, `Insight(text, confidence, n_postings, evidence_ids)`,
`Recommendation`, `HiringOutlook(label, reason, basis)`, `Analysis`, `MarketBrief`.

---

## 4. Node & module responsibilities

| Node | Module | Does | LLM? |
|---|---|---|---|
| intake | `nodes/intake.py` | parse request → `RoleQuery`; set `needs_clarification` | structured out |
| clarify | `nodes/clarify.py` | `interrupt()` with questions; merge answers; `clarify_rounds++` | — |
| revalidate | `nodes/clarify.py` | recheck request; set `needs_clarification` / `unresolved` | structured out |
| stop_gracefully | `nodes/write.py` | honest "insufficient info" brief (no fabrication) | — |
| plan_search | `nodes/plan.py` | build `SearchPlan` (title variants, posting-date range, target_n) | structured out |
| fetch_postings | `nodes/fetch.py` | model drives `search_jobs`; dedupe; relevance filter; cap calls | tool calling |
| broaden | `nodes/broaden.py` | another title / next page, then a wider date range (**never location**); ≤2 | — |
| analyse | `nodes/analyse.py` | batch postings; LLM extracts skills; Python stats | structured out |
| write_brief | `nodes/write.py` | Python writes every quantitative statement; LLM adds an optional qualitative reading | structured out |

**Pure-Python modules (no LLM, unit-tested):**
- `config.py` — **configurable** budgets (env-overridable): `MAX_API_CALLS`, `MAX_LLM_CALLS`, `ENOUGH`, `FLOOR`, thresholds.
- `tools/adzuna.py` — `@tool search_jobs(...)` + cached client; **provider-modular**; flags cache vs live.
- `analysis/geography.py` — `resolve_location(texts, location, role)`: scope from the user's words; detects several markets.
- `analysis/dates.py` — `requested_max_days(text)`, `split_by_age(postings, days, now)`.
- `analysis/dedup.py` — `dedupe(postings, seen_ids)` by Adzuna `id`.
- `analysis/relevance.py` — `filter_relevant(postings, role)` — **separate from dedupe** (refinement 3).
- `analysis/salary.py` — `salary_stats(postings)` (disclosed, non-predicted; median + IQR; disclosure rate).
- `analysis/skills.py` — `merge_skills(...)` (count once/posting; alias map).
- `analysis/confidence.py` — `confidence(n)` per metric.
- `analysis/outlook.py` — `outlook(analysis)` — **demand-side heuristic only**.
- `llm.py` — `make_llm()` Groq primary; `gpt-oss-20b` fallback. `state.py`, `graph.py`, `cli.py`.

---

## 5. Data flow

```
raw_request → RoleQuery → [clarify + revalidate?] → SearchPlan → model-driven Adzuna calls
  → raw postings → dedupe(id) → relevance filter → UNIQUE RELEVANT postings
  → batches → per-batch skill extraction (LLM) + stats (Python)
  → Analysis (each Insight carries n_postings + confidence + evidence_ids)
  → prose (LLM) + assembly (Python) → MarketBrief (JSON + Markdown) + run_notes
```

**Salary (refinement 4 — verified):** Adzuna `salary_min/max` are **annual, local currency**
(IN=INR, US=USD), confirmed from real data (₹5–16L, $90–358k) and consistent with Adzuna's
annualised convention; documented as an assumption in the brief. Split **disclosed**
(`salary_is_predicted="0"`) from **predicted** (`="1"`). Primary median/IQR use disclosed, non-predicted
salaries; report disclosure rate and predicted-excluded count. **Do not drop a salary for being
unusually low** — only the predicted flag excludes a value.

**Counts (refinement 2):** `query_match_counts` are **query-specific search matches**, reported as
such — *not* verified market size, and **never summed across overlapping queries** as unique jobs.
All statistics are computed over **unique, relevant postings actually analysed** (`len(postings)`).

**Traceability (refinement 5):** every `Posting` keeps `id` + `redirect_url`; every `Insight` lists
`evidence_ids`; **all numbers in the brief come from Python-computed stats**, never the LLM.

---

## 6. Error handling & retry limits

| Failure | Handling |
|---|---|
| Adzuna timeout / 5xx | per-call retry w/ backoff, **retries counted in the budget** |
| Adzuna 429 (quota) | stop live calls, continue with what we have, note it |
| Too few postings | broaden **≤2×** (title or next page, then date range), then analyse what we have + say so |
| Malformed LLM structured output | retry once → fallback model (`gpt-oss-20b`) → safe default + Low confidence; every attempt counted |
| LLM rate limit (429) | wait as told (≤30 s), one retry per model, counted |
| Several locations requested | ask which single market; never choose |
| Vague clarify answer | `revalidate`; re-ask ≤1; if unsearchable → `stop_gracefully` (no invented role) |
| Empty / niche | valid brief saying "insufficient data"; **never fabricate numbers** (refinement 9) |
| Prompt injection in job text | treat JD as **data**, delimited; ignore embedded instructions |

**Budgets (refinement 6):** all configurable in `config.py` / env — `MAX_API_CALLS` (default 8),
`MAX_LLM_CALLS` (default 16), broaden ≤2, clarify re-ask ≤1. **Retries count against the caps.**
Responses cached to disk and `from_cache` flagged so cached vs live is always clear. Protects the
remaining ~23 Adzuna calls.

**Honest fallbacks (refinement 9):** when a stat can't be computed it is reported as "not available"
with Low confidence — the agent never invents a median, count, or evidence.

---

## 7. Architecture decision records (ADRs)

- **ADR-1** A single `StateGraph` keeps routing and state transitions easy to trace.
- **ADR-2** Deterministic graph + LLM-in-nodes; Python owns all math — traceability.
- **ADR-3** Groq `gpt-oss-120b` (free, no card); OpenAI dropped (India card-only billing, $0 credit).
- **ADR-4** Model drives the fetch tool; graph bounds the broaden loop.
- **ADR-5** Per-metric confidence from each metric's own evidence.
- **ADR-6** Compensation from **disclosed, non-predicted** salaries; disclosure rate reported; **no magnitude-based exclusion**.
- **ADR-7** Dedup by Adzuna `id` (distinct openings may share title/company/location).
- **ADR-8** No silent geo broadening; location only with explicit user approval.
- **ADR-9** Hiring outlook = **limited demand-side heuristic**, not a measure of candidate availability or hiring difficulty; stated as such.
- **ADR-10** `MemorySaver` checkpointer — simple, in-process.
- **ADR-11** Tool-calling and structured-output in separate LLM nodes.
- **ADR-12** Adzuna responses cached + sanitized fixtures — protect 25-call quota.
- **ADR-13** Honest fallbacks — never fabricate missing statistics or evidence.
- **ADR-14** Relevance filtering is a **separate step** from deduplication.
- **ADR-15** Geographic scope is read from the user's text: narrower comma parts are kept; alternatives (or/and//) are asked about, and so is any reading it is unsure of.
- **ADR-16** Posting-date range: 30 days by default, widened to 90 then 180 within the 2 retries; a range the user states is never widened. Undated or older postings are excluded, in Python.
- **ADR-17** The model never writes numbers. Its interpretation gets only skills found in ≥10% of postings, is rejected if it contains quantities, rankings, trends, pay or supply claims, and is labelled unverified.
- **ADR-18** Every posting's skills are read: batch size grows with the result set (≤30) to fit the call budget; anything unread is stated in the Summary. With no calls left to read an answer, the graph stops instead of asking.
- **ADR-19** A title must contain the role as a phrase (or inverted: "Analyst - Data"); a synonym may add only neutral words; every word of the model's role must come from the user.
- **ADR-20** The country must agree with the written place or be named by the user; the model alone never decides it.
- **ADR-21** Date eligibility is an exact timezone-aware comparison; unsupported date wording is asked about, never replaced by the default; the latest statement wins.
- **ADR-22** The outlook's demand measure is the first query's match count, stored as the baseline.
- **ADR-23** Salary confidence drops one level when one employer supplies ≥50% or two ≥75%.
- **ADR-24** Cache entries carry a retrieval time and expire after 24 h; cached-only replay uses any age and says so. Total quota is reserved under a cross-process file lock.
- **ADR-25** `floor_postings` is the stopping criterion; `target_postings` is informational.

---

## 8. Testing & acceptance criteria

**Unit (pure modules, inline sanitized fixtures, no live API):**
- dedup: same `id` twice → one; different ids, same title → both kept.
- relevance: off-role postings dropped; on-role kept (counted in `dropped_irrelevant`).
- salary: predicted excluded; **low values kept**; median/IQR correct; disclosure rate correct.
- skills: `postgres`/`postgresql` merged; counted once per posting.
- confidence: thresholds (High ≥30, Medium 10–29, Low <10) map correctly.
- outlook: proxy score → correct label + honest basis string.

**Integration (mocked/cached fetch, no quota spent):**
- Clear ("Data Analyst, Bangalore") → straight through → valid brief.
- Ambiguous ("Engineer, Texas") → `interrupt()` → resume → valid brief.

**Acceptance (done):** graph compiles; both routing edges exercised; pause/resume works on one thread;
brief has **all 5 sections** (Summary, Insights, Recommendations, Hiring outlook, Run notes); every
number traces to analysed postings; no crash on empty data.

---

## 9. Implementation milestones

**Day 1 — skeleton:** `state.py` (+Pydantic) → `config.py` → `llm.py` → `tools/adzuna.py` (cached) →
minimal `graph.py` (intake→clarify[interrupt]→fetch→stub) + `MemorySaver` + `cli.py`.
*Done when:* ambiguous request pauses, resumes, fetches real (cached) postings.

**Day 2 — analysis & brief:** `analysis/*` (+unit tests) → `analyse` (batched) → both conditional
edges + broaden → `write_brief` (JSON + Markdown, confidence, run notes).
*Done when:* "Data Analyst, Bangalore" yields a full brief; every number traces to postings.

**Day 3 — hardening and release preparation** — edge cases → 2 sample runs in `samples/` → README + `.env.example` →
1-page write-up (from this doc) → *(if core solid)* Streamlit pause UI → *(if time)* deploy → demo.

**Build order (one module at a time):** `state.py` → `config.py` → `llm.py` → `tools/adzuna.py` →
`analysis/*` (+tests) → nodes → `graph.py` → `cli.py` → UI.

**Fallback (cut bottom-up):** deploy → Streamlit → Send parallelism → 2nd pause → fallback model.
**Never cut:** two conditional edges, interrupt/resume, Pydantic output, traceable numbers, two sample runs.
