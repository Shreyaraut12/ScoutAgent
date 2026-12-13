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
| `--cached-only` | Never call Adzuna; replay responses cached on this machine, of any age |
| `--overwrite` | Replace an existing report with the same thread ID |

`--cached-only` stops Adzuna calls only: the language model is still called live, so a Groq key and
quota are needed.

Each run writes `brief.md`, `brief.json` and `evidence.json` to `reports/<thread-id>/`. A brief has
exactly five sections: **Summary, Insights, Recommendations, Hiring outlook, Run notes.** Country
support is whatever Adzuna covers (India, US, UK and others).

The cache lives in `.cache/adzuna/` and is not committed, so a fresh clone needs live Adzuna calls
for its first run. Outside `--cached-only`, a cached search older than 24 hours is fetched again.
Every brief states when its job data was retrieved. Two recorded runs are in [`samples/`](samples/).

## Web app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The app opens straight to the research box. It runs the same graph as the CLI on any request you type,
asks in a chat when something is unclear, and resumes the same thread with your own words. Every run
uses real Groq and Adzuna quota. There is no login.

| Variable | Needed | Meaning |
|---|---|---|
| `GROQ_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | yes | Provider keys; without them research is disabled |
| `SCOUT_APP_MAX_RUNS` | no | Research runs per server process, all visitors together (default 3) |
| `GROQ_MODEL`, `GROQ_FALLBACK_MODEL`, `SCOUT_*` | no | As for the CLI (`scout/config.py`) |

Set them in `.env` locally, or as top-level entries in the host's Streamlit secrets.

**What the screen shows.** A five-step indicator (Understand, Clarify, Search, Analyse, Generate
brief) that follows the graph nodes as they run; a heading with the role and location actually
researched; skill-extraction coverage; metrics, employers, the five brief sections, confidence,
evidence links and retrieval date; and downloads of the brief and evidence.

**Presentation.** Rupee amounts use Indian grouping (₹8,50,000) on screen and in the Markdown
download; the JSON downloads are unchanged. A single disclosed salary is labelled as too little
evidence for a market benchmark. "please", "thanks" and "I meant" are trimmed from clarification
answers before they reach the agent, which would otherwise read them as part of a place name.

**Sessions are not saved.** The thread, checkpoint, conversation and report live in the browser
session and the server's memory. Reloading the page or restarting the server loses them.

**Safeguards.** A web run makes at most three Adzuna calls, retries included. A lifetime cap of 20
Adzuna calls is reserved under a file lock, so concurrent sessions cannot overspend it. Each run has a
model-call budget, reruns never repeat a call, and each server process accepts a limited number of
runs.

**Limits of quota enforcement on Streamlit Community Cloud.**
- The Adzuna ledger and cache are files in `.cache/`. The host's disk is temporary: a reboot,
  redeploy or wake from sleep resets the count to zero, so the 20-call cap is **not durable**. The
  run limit is held in memory and resets too.
- With no login, anyone with the URL can use up the run limit or, across restarts, the provider
  quota. The only hard backstop is the limit Adzuna and Groq enforce on the account.
- There is no shared daily cap on Groq tokens.
- To reduce exposure: restrict viewers in the host's sharing settings, keep the URL unpublished, and
  revoke or remove the keys when the app is no longer needed. A durable cap needs storage that
  survives restarts, which this app does not have.

## Deploying to Streamlit Community Cloud

| Setting | Value |
|---|---|
| Entry point | `app.py` (dependencies come from `requirements.txt`) |
| Python | 3.12, chosen under *Advanced settings* when the app is created |
| Secrets | the block below, pasted under *Advanced settings* |

```toml
ADZUNA_APP_ID = "..."
ADZUNA_APP_KEY = "..."
GROQ_API_KEY = "..."
SCOUT_APP_MAX_RUNS = "3"   # optional
```

Keep the entries at the top level, not under a `[section]`. Never commit `.env` or
`.streamlit/secrets.toml` (both are gitignored).

## Adzuna data: attribution and terms

Job and salary data come from [The Adzuna API](https://www.adzuna.co.uk/). The app credits it on
every screen, labels listed postings, and links each one to its Adzuna page; the Markdown brief
carries the same credit.

The [API terms](https://developer.adzuna.com/docs/terms_of_service) as read on 2026-12-13, not legal
advice:
- Permitted uses are personal job search, publishing Adzuna listings or salary estimates, and
  personal or academic research. Other uses, including commercial analysis and resale, need
  Adzuna's written agreement.
- Organisations get a 14-day trial for checking coverage and usability; aggregate figures such as
  average salaries or vacancy counts may not be used beyond that without written consent, and a
  revenue- or lead-generating product needs a licence.
- If access ends, Adzuna data must be removed from your web pages.
- The terms say nothing about caching, user downloads, public repositories or sending data to a
  third-party language model. This project does all four (`samples/` holds real postings), so ask
  Adzuna before relying on it beyond evaluation or research.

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

This is a deterministic workflow with constrained model tool selection: the graph decides whether to
search or broaden, and the model chooses among approved titles. The model calls the search tool in one node and returns structured output in others; the two are
never combined. Python checks each tool call and replaces any title, place or country the user did
not approve.

## Human in the loop

The graph pauses with `interrupt()` and continues with `Command(resume=...)` on the same thread ID,
using `MemorySaver`. It asks when:

- the role or location is missing;
- the role is too broad (for example *"Engineer"*);
- several markets are named (*"Bangalore or Pune"*);
- the country cannot be confirmed from the place, or contradicts it;
- date wording cannot be turned into a range (*"since December"*);
- the location cannot be read with confidence (*"South Bangalore"*, *"Fintech, Bangalore"*).

It never picks a default country or widens the area. After the clarification limit it either stops
and says what is missing, or searches a broad role and says so.

## Key design decisions

- **Role and location come from the user's words.** The model may not change the occupation or pick
  a country the place does not support. Narrower parts (*"Austin, Texas"*) are kept.
- **Relevance:** a title must name the role as a phrase (*"Data Analyst"* or *"Analyst - Data"*), so
  *"Analyst - Data Engineer"* is excluded.
- **Dates:** postings from the last 30 days by default, widened to 90 and then 180 within at most two
  broadening retries. A range you state is never widened, and the latest statement wins. Undated,
  future-dated or older postings are excluded, to the second.
- **Salary:** employer-disclosed figures only, never predicted ones, with the disclosure rate shown.
  If one employer supplies half of them, or two supply three quarters, the brief says so and lowers
  confidence.
- **Skills** must appear in the posting text and are counted once per posting. Large result sets are
  read in batches and merged.
- **Evidence:** `evidence.json` lists the postings behind each skill and each insight.
- **Outlook** is a demand-side heuristic based on the first search, unaffected by later broadening. Candidate supply is not measured, and each brief says so.
- **Summary:** Python writes every quantitative sentence. A model interpretation is optional,
  filtered and labelled *not verified*.
- **Budgets:** per-run and lifetime caps on Adzuna calls, a per-run cap on model calls (retries
  included), reserved under a file lock so concurrent runs cannot overspend. Running out produces a
  brief that states what is missing.
- **Privacy:** tracking parameters that carry the app ID are removed before caching.

The full design and decision record is in [`docs/DESIGN.md`](docs/DESIGN.md). Budgets and thresholds
can be overridden with the `SCOUT_*` environment variables listed in `scout/config.py`.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

The tests need no keys or network: the model and HTTP layer are faked. They cover both routing
decisions, pause and resume, role, location and date rules, budgets, concurrency, hostile input,
missing data, API and model failures, more than 200 postings, and an audit that recomputes the
figures in both samples from their evidence. The web app is driven headlessly: pause and resume on one thread, shared budgets across
sessions, no repeated calls on reruns, and report presentation.

## Limitations

- **Thin data.** Adzuna returns descriptions of about 500 characters and often no salary, so skill
  counts are lower bounds and salary figures can rest on few postings.
- **Sample, not census.** A run analyses at most a few pages of results. Match counts are search
  results, not market size.
- **No gazetteer.** Location reading is rule-based. It asks when unsure, which can mean an extra
  question, and it can still misread unusual phrasing. *"Delhi NCR"* matches no postings.
- **Free-tier rate limits.** Groq allows 8,000 tokens per minute and 200,000 per day for the primary
  model. Near either limit, skills may be read from only part of the postings, or none (the brief says
  so). The fallback model often fails to return structured output.
- **Strict relevance** also drops some near-synonyms (*"Data Operation Analyst"*, *"Data Science
  Analyst"*). Adjacent levels such as *"Data Analyst Intern"* are kept.
- **Seniority** is not used to filter; a senior request is answered from all levels, and says so.
- **Skills** show that a term appears in a posting, not that the employer requires it.
- **Countries** are confirmed from a short built-in list; an unlisted town means one extra question.
- **More than 200 postings** is verified with a faked model only; default settings fetch at most 150.
- **Country-wide searches** have not been tested against the live API.
- **Data rights** are limited by Adzuna's terms (see above).
- **A paused run is not saved to disk;** it cannot be resumed after the program exits.
- The web app keeps a paused run and its report in the browser session; reloading loses them.
