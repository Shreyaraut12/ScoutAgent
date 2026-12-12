# Talent Market Scout Agent

A human-in-the-loop [LangGraph](https://langchain-ai.github.io/langgraph/) agent that turns a
hiring request such as *"We need to hire a Data Analyst in Bangalore"* into an evidence-backed
talent-market brief, using live job postings from Adzuna and a Groq-hosted language model.

Every number in a brief is computed by Python from the collected postings. The model reads and
classifies text; it never calculates a statistic.

## Setup

Requires Python 3.12 and free API keys for [Adzuna](https://developer.adzuna.com) and
[Groq](https://console.groq.com).

```powershell
py -3.12 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
Copy-Item .env.example .env
```

Fill in `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and `GROQ_API_KEY` in `.env` (gitignored). On macOS or
Linux, use `python3.12`, `.venv/bin/python` and `cp`.

## Running

```powershell
.\.venv\Scripts\python.exe -m scout.cli "We need to hire a Data Analyst in Bangalore"
```

If the request is incomplete or ambiguous, the CLI asks and waits for your answer.

| Option | Effect |
|---|---|
| `--answer TEXT` | Supply a clarification answer in advance (repeatable) |
| `--thread-id ID` | Name the run; also names its output folder |
| `--out DIR` | Output directory (default `reports/`) |
| `--cached-only` | Never call Adzuna; use only responses already cached on this machine |

Each run writes `brief.md`, `brief.json` and `evidence.json` to `reports/<thread-id>/`. A brief has
exactly five sections: **Summary, Insights, Recommendations, Hiring outlook, Run notes.** Country
support is whatever Adzuna covers (India, US, UK and others).

The cache lives in `.cache/adzuna/` and is not committed, so a fresh clone needs live Adzuna calls
for its first run. Two complete recorded runs are in [`samples/`](samples/).

## Architecture

```mermaid
flowchart TD
    A[intake] -->|complete| P[plan_search]
    A -->|missing or unclear| C[clarify: interrupt]
    C --> R[revalidate]
    R -->|still unclear| C
    R -->|resolved| P
    R -->|cannot proceed| S[stop_gracefully]
    A -->|no LLM budget to read an answer| S
    P --> F[fetch_postings: model-driven tool call]
    F -->|fewer than 25, retries left| B[broaden]
    B --> F
    F -->|otherwise| N[analyse]
    N --> W[write_brief]
```

| Path | Responsibility |
|---|---|
| `scout/graph.py`, `scout/nodes/` | The `StateGraph`, conditional routing and one module per node |
| `scout/analysis/` | Deterministic functions: location, dates, relevance, de-duplication, salary, skills, demand, outlook |
| `scout/tools/adzuna.py` | Cached, budget-aware job search exposed as a LangChain tool |
| `scout/llm.py` | The only place a model is chosen: `openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b` |
| `scout/state.py`, `scout/config.py` | Typed state and every budget and threshold |

The model calls the search tool in one node and returns structured output in others; the two are
never combined. Python checks each tool call and replaces any title, place or country the user did
not approve.

## Human in the loop

The graph pauses with `interrupt()` and continues with `Command(resume=...)` on the same thread ID,
using `MemorySaver`. It asks when:

- the role or location is missing;
- the role is too broad (for example *"Engineer"*);
- several markets are named (*"Bangalore or Pune"*);
- the location cannot be read with confidence (*"South Bangalore"*, *"Fintech, Bangalore"*).

It never picks a default country or widens the area. After the clarification limit it either stops
and says what is missing, or searches a broad role and says so.

## Key design decisions

- **Location comes from the user's words.** Narrower parts (*"Austin, Texas"*) are kept.
- **Dates:** postings from the last 30 days by default, widened to 90 and then 180 within at most two
  broadening retries. A range you state is never widened. Undated postings are excluded.
- **Salary:** employer-disclosed figures only, never predicted ones, with the disclosure rate shown.
- **Skills** must appear in the posting text and are counted once per posting. Large result sets are
  read in batches and merged.
- **Outlook** is a demand-side heuristic. Candidate supply is not measured, and each brief says so.
- **Summary:** Python writes every quantitative sentence. A model interpretation is optional,
  filtered and labelled *not verified*.
- **Budgets:** per-run and lifetime caps on Adzuna calls, a per-run cap on model calls (retries
  included). Running out produces a brief that states what is missing.
- **Privacy:** tracking parameters that carry the app ID are removed before caching.

The full design and decision record is in [`docs/DESIGN.md`](docs/DESIGN.md). Budgets and thresholds
can be overridden with the `SCOUT_*` environment variables listed in `scout/config.py`.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

The tests need no keys or network: the model and HTTP layer are faked. They cover both routing
decisions, pause and resume, location and date rules, budgets, missing data, API and model
failures, and more than 200 postings.

## Limitations

- **Thin data.** Adzuna returns descriptions of about 500 characters and often no salary, so skill
  counts are lower bounds and salary figures can rest on few postings.
- **Sample, not census.** A run analyses at most a few pages of results. Match counts are search
  results, not market size.
- **No gazetteer.** Location reading is rule-based. It asks when unsure, which can mean an extra
  question, and it can still misread unusual phrasing. *"Delhi NCR"* matches no postings.
- **Free-tier rate limits.** Groq allows 8,000 tokens per minute, so a run takes about a minute and
  back-to-back runs may read skills from only part of the postings (the brief says so).
- **More than 200 postings** is verified with a faked model only; default settings fetch at most 150.
- **Country-wide searches** have not been tested against the live API.
- **A paused run is not saved to disk;** it cannot be resumed after the program exits.
- Command line only; there is no web interface.
