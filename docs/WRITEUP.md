# ScoutAgent — Architecture and Design Write-Up

**Author:** Shreya Raut

## 1. Architecture

ScoutAgent is a human-in-the-loop AI agent that converts natural-language hiring requests into evidence-backed talent market briefs.

I chose LangGraph because the research process is not always linear. An incomplete request requires clarification, while insufficient search results require controlled retries. A `StateGraph` makes these transitions explicit and predictable.

The workflow consists of nine nodes that share a `TypedDict` state, while Pydantic models validate structured requests, search plans, job postings and final reports.

The system separates LLM-based semantic tasks, such as request interpretation and skill extraction, from deterministic Python calculations. This reduces the risk of unsupported numerical claims. Adzuna is integrated as a LangChain tool bound to the model, with Python enforcing the approved search scope.

## 2. Human-in-the-Loop

When a request contains missing or ambiguous information, the graph routes to a clarification node that pauses execution using `interrupt()`.

An in-memory checkpointer preserves the workflow state under a unique thread ID. Once the user responds, `Command(resume=...)` resumes the same workflow. The request is revalidated before research begins.

For example, when a user requests a Data Engineer in Pune or Bangalore, ScoutAgent asks which market to analyse and searches only the confirmed location.

Clarification attempts are bounded to avoid indefinite loops.

## 3. Failure Modes and Trade-offs

- **Unresolved requests:** If essential details remain missing after clarification, the agent stops without searching or guessing.
- **Insufficient postings:** Search is broadened at most twice through approved title variants, pagination or date ranges, without changing the confirmed location.
- **Missing salary information:** Only employer-disclosed salaries are used. In the Pune sample, only one of 44 postings disclosed pay, so the agent withheld a salary band and flagged low confidence.
- **LLM and API failures:** Retries, fallback models, caching and usage budgets manage provider errors. If recovery fails, the agent reports available findings and explicitly identifies missing information.
- **Incomplete skill information:** Truncated descriptions and partial extraction can underestimate skill frequency.
- **Hiring outlook:** The classification is a demand-side heuristic, not a direct measurement of candidate availability.
- **Persistence:** In-memory checkpoints are lost on restart, and hosted usage counters are not durable.

## 4. What's Next

My next priorities would be persistent checkpointing, durable API usage tracking, improved skill and employer normalisation, and seniority-aware filtering.

I would also introduce search-plan approval, parallel batch analysis using LangGraph `Send`, and candidate-supply data to produce a more comprehensive hiring outlook.

The goal is to improve analytical reliability and scalability while retaining transparent, evidence-backed recommendations.