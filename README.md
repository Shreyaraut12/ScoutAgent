# ScoutAgent

**A human-in-the-loop AI agent for talent market research.**

ScoutAgent helps Customer Success Managers (CSMs) make informed hiring decisions by analysing real-world job postings across different roles and locations.

Built using LangGraph and LangChain, the agent interprets natural-language hiring requests, resolves ambiguities through human interaction, retrieves relevant job postings from Adzuna, and generates structured, evidence-backed market briefs covering compensation, hiring demand, skills and competing employers.

The system combines LLM-based reasoning with deterministic Python calculations to improve reproducibility, transparency and traceability.

**Live Application:** [Explore ScoutAgent](https://scoutagent-ai.streamlit.app/)

## Application Preview

**Home:** describe the role and location in plain language.

![ScoutAgent home screen with the request box and two example requests](docs/screenshots/home.png)

**Clarification:** the agent asks which market to search before it spends any job search calls.

![ScoutAgent asking whether to search Pune or Bangalore](docs/screenshots/clarification.png)

**Report:** headline figures with a confidence level, and a warning when the evidence is too thin.

![Data Engineer report for Pune with metric cards and a salary benchmark warning](docs/screenshots/report.png)

**Summary and insights:** each insight lists the postings behind it.

![Report summary and insights with expandable evidence](docs/screenshots/evidence.png)

## The problem

A Customer Success Manager is often asked by a client, at short notice, whether a role will be hard
to fill, what it pays and which skills employers ask for. Answering by browsing job boards is slow,
and the result is hard to defend. ScoutAgent produces a first, sourced view for that conversation,
and says where the data is too thin to support an answer. It is a starting point for judgement, not
a salary survey or a measure of the candidate pool.

## Features

- Accepts a request in plain language and asks for a missing, broad or ambiguous role, location or
  date range, then resumes the same run with the answer.
- Searches Adzuna, removes duplicates and irrelevant titles, and broadens by title, result page or
  date range when results are few. It never widens the location.
- Uses the language model to extract skills; Python validates and aggregates them.
- Computes salary (employer-disclosed only), skill counts, employers, posting age and a demand-side
  hiring outlook in Python, with a confidence level for each.
- Produces a brief with five sections: Summary, Insights, Recommendations, Hiring outlook, Run notes.
- Web app and command line over the same graph; downloads of the brief (Markdown, JSON) and the
  evidence (JSON).
- Says so when something is unavailable instead of filling the gap.

## How it works

```mermaid
flowchart TD
    START([start]) --> intake
    intake -->|request is clear| plan_search
    intake -->|missing or unclear| clarify
    intake -->|unclear and no model calls left| stop_gracefully
    clarify -->|"interrupt(), resumed with the answer"| revalidate
    revalidate -->|still unclear, may ask again| clarify
    revalidate -->|resolved| plan_search
    revalidate -->|cannot proceed| stop_gracefully
    plan_search --> fetch_postings
    fetch_postings -->|fewer than 25 relevant and options left| broaden
    broaden --> fetch_postings
    fetch_postings -->|enough, or no options left| analyse
    analyse --> write_brief
    write_brief --> END([end])
    stop_gracefully --> END
```

| Node | What it does |
|---|---|
| `intake` | The model extracts role, location and country; Python checks them against the user's words |
| `clarify` | Pauses the graph with `interrupt()`; `Command(resume=...)` continues it on the same thread |
| `revalidate` | Re-checks the request with the answers. By default it asks at most twice |
| `plan_search` | Fixes the location and date range and accepts only strict synonyms of the job title |
| `fetch_postings` | The model calls the search tool; Python replaces anything outside the approved plan, then filters |
| `broaden` | Tries another title, the next page or a wider date range (at most twice) |
| `analyse` | The model extracts skills in batches; Python validates each against the posting text, aggregates them and computes all statistics |
| `write_brief` | Python writes the quantitative summary; an optional model interpretation is labelled *not verified* |
| `stop_gracefully` | Writes a brief stating what is missing, without searching |

After the last permitted question, a role that is still broad (for example *"Engineer"*) is searched
as given and flagged. A missing role, location or unreadable date range stops the run.

## Tech Stack

| Technology | Used for |
|---|---|
| Python 3.12 | Application code and every calculation |
| LangGraph | The state graph, conditional routing, pause and resume, in-memory checkpoints |
| `TypedDict` | Defines the graph state (`ScoutState`) shared between nodes |
| LangChain Core | The job search exposed as a tool; model messages |
| Groq (`openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`) | Reading the request, choosing a title, extracting skills, one qualitative sentence |
| Pydantic | Validates data and structured LLM output; defines the domain and report models |
| Adzuna API | Job postings and match counts |
| Streamlit | Web interface and hosting on Streamlit Community Cloud |
| requests, python-dotenv | Adzuna HTTP calls; local configuration |
| pytest | Offline tests, with the model and HTTP layer faked |

## Getting Started

You need Python 3.12 and free API keys from [Adzuna](https://developer.adzuna.com) and
[Groq](https://console.groq.com). The commands are for Windows PowerShell; on macOS or Linux use
`python3.12`, `.venv/bin/python` and `cp` (not tested there, although the hosted app runs on Linux).

```powershell
git clone https://github.com/Shreyaraut12/ScoutAgent.git
cd ScoutAgent
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in the three keys in `.env`, which is gitignored:

```ini
ADZUNA_APP_ID=your-adzuna-app-id
ADZUNA_APP_KEY=your-adzuna-app-key
GROQ_API_KEY=your-groq-api-key
```

| Variable | Needed | Meaning |
|---|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `GROQ_API_KEY` | yes | Provider credentials |
| `GROQ_MODEL`, `GROQ_FALLBACK_MODEL` | no | Override the models above |
| `SCOUT_APP_MAX_RUNS` | no | Web research runs per server process, all visitors together (default 3) |
| `SCOUT_*` | no | Budgets and thresholds, listed in [`scout/config.py`](scout/config.py) |

### Web app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Command line

```powershell
.\.venv\Scripts\python.exe -m scout.cli "We need to hire a Data Analyst in Bangalore"
```

The CLI prints any questions and waits for answers, then writes `brief.md`, `brief.json` and
`evidence.json` to `reports/<thread-id>/`.

| Option | Effect |
|---|---|
| `--answer TEXT` | Give a clarification answer in advance (repeatable) |
| `--thread-id ID` | Name the run and its output folder |
| `--out DIR` | Output directory (default `reports/`) |
| `--cached-only` | Make no Adzuna calls; use responses already cached on this machine |
| `--overwrite` | Replace a report with the same thread ID |

`--cached-only` still calls the language model. A fresh clone has no cache, so its first run for any
search needs live Adzuna calls.

### Deploying

On Streamlit Community Cloud set the entry point to `app.py`, choose Python 3.12 under *Advanced
settings*, and paste the three variables as top-level TOML secrets (`NAME = "value"`).

## Example requests

| Request | What happens |
|---|---|
| *We need to hire a Data Analyst in Bangalore* | Clear: research starts straight away |
| *We need to hire an Engineer in Texas* | Asks which kind of engineer |
| *Data Engineer in Pune or Bangalore* | Asks which single market to search |
| *We need to hire a Data Analyst* | Asks for the location |

## Sample runs

Two genuine runs, with their briefs unedited.

| Run | Data retrieved | Brief | Details |
|---|---|---|---|
| Clear: *Data Analyst in Bangalore* (command line, no questions) | 2026-12-12 | [Markdown](samples/clear-data-analyst-bangalore/brief.md) · [JSON](samples/clear-data-analyst-bangalore/brief.json) | [notes](samples/clear-data-analyst-bangalore/README.md) |
| Ambiguous: *Data Engineer in Pune or Bangalore* (web app, one question) | 2026-12-14 | [Markdown](samples/ambiguous-data-engineer-pune/brief.md) · [JSON](samples/ambiguous-data-engineer-pune/brief.json) | [notes](samples/ambiguous-data-engineer-pune/README.md) |

In the second run the agent asked which single market to search and was answered *"Pune"*. It
analysed 44 relevant postings and read skills from all of them. Only one disclosed a salary, so the
brief recommends no salary band.

The raw Adzuna evidence behind these briefs is not distributed. Each run's notes record its checksum.

## Project structure

```text
app.py              Streamlit entry point
scout/
  graph.py          StateGraph, routing, start and resume
  nodes/            One module per workflow node
  analysis/         Location, dates, relevance, de-duplication, salary, skills, demand, outlook
  tools/adzuna.py   Cached, budget-limited job search
  ui/               Web screens, progress, report formatting
  llm.py            Model selection, retries and fallback
  state.py          TypedDict graph state and Pydantic models
  config.py         Budgets and thresholds
  cli.py            Command-line interface
samples/            Briefs and notes for the two sample runs
tests/              Offline test suite
docs/DESIGN.md      Design and decision record
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

451 tests passed when last run on 2026-12-14 (Windows, Python 3.12). They need no keys or network.
They cover routing, pause and resume, role, location and date rules, budgets and concurrency, hostile
input, missing data, provider failures and the web app (driven headlessly). The sample briefs are
checked for internal consistency. Ten further checks recompute their figures from the raw evidence,
which is not in the repository, so a fresh clone reports 441 passed and 10 skipped.

## Engineering decisions

- **Controlled agent orchestration.** The graph decides whether to ask, search or broaden. The model
  works inside nodes, and tool calling and structured output are never combined in one call.
- **Python owns the numbers.** The model never computes a statistic or writes a quantitative claim.
- **The user owns the scope.** Role and location must come from the user's words. The country is
  never defaulted and the area is never widened.
- **Honest evidence.** Predicted salaries are excluded, the disclosure rate is shown, confidence drops
  when one or two employers supply most salaries, and match counts are never presented as market size.
- **Budgets first.** Adzuna calls are reserved under a file lock before they are made: 3 per web run,
  8 per CLI run and 20 in total. Responses are cached for 24 hours and each brief shows when its data
  was retrieved. Tracking parameters carrying the app ID are removed before caching.

The full record is in [docs/DESIGN.md](docs/DESIGN.md).

## Known limitations

- **Thin data.** Adzuna descriptions are about 500 characters and often omit salary, so skill counts
  are lower bounds and salary figures can rest on very few postings.
- **A sample, not a census.** A run reads a few pages of results at most.
- **Rule-based location reading.** It can ask an unnecessary question or misread unusual phrasing
  (*"Delhi NCR"* matches nothing). Filler in a CLI answer (*"Pune please"*) is read as part of the
  place; the web app trims the common cases.
- **Free-tier model limits** can leave skills partly read or unread. The brief says so.
- **Strict title matching** drops some near-synonyms. Seniority is not used to filter.
- **In-memory session state.** A paused run or report is lost on reload or restart.
- **The public quota cap is not durable.** The hosted app has no login, and its Adzuna count and run
  limit reset when the host restarts. The providers' own account limits are the only hard stop.
- **Not tested live:** country-wide searches and result sets above 200 postings.

## Future improvements

- A persistent checkpointer and quota counter that survive restarts.
- A pause for the user to approve the search plan.
- Parallel batch analysis using LangGraph Send.
- Long-term memory of earlier research with a LangGraph `Store`.
- A geographic gazetteer, skill-name normalisation and seniority filtering.
- Candidate-supply data, so the outlook covers more than demand.

## Data source and attribution

Salary and vacancy data: [The Adzuna API](https://www.adzuna.co.uk/). The app credits it on every
screen, labels listed postings and links each to its Adzuna page.

Use of the data is governed by the [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service).
Attribution does not by itself grant a right to redistribute it, and commercial use needs Adzuna's
written agreement.
