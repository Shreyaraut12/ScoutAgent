# Sample run: Data Engineer in Pune or Bangalore

## Request
`Data Engineer in Pune or Bangalore`

## Clarification
**ScoutAgent asked:** You mentioned Pune and Bangalore. Which single market should this search cover? (Run a separate search for the others.)

**Answer:** `Pune`

## What the run did
The request named two markets, so the graph paused with `interrupt()` before any search. After the
answer it resumed the same run, searched Pune only and produced the brief. It made 1 Adzuna call and
7 language model calls.

- 50 postings returned, 44 relevant; skills read from all 44.
- 1 posting disclosed a salary (INR 850,000), so no salary band is recommended.
- Demand-side outlook: Favourable. Candidate supply is not measured.
- IBM, Citigroup and Cummins lead the employers. "Cummins Inc." and "Cummins" are counted separately.

## Provenance
- A run of the ScoutAgent web app; `brief.md` and `brief.json` are its downloads, unedited.
- **Data retrieved: 2026-12-14** from the live Adzuna API.

## Evidence
The raw evidence file holds Adzuna posting data and is not distributed. SHA-256 of its canonical
JSON: `69674f328a18a73005be0a4551af333c9c50ab6e2ce90c4f40416065692f9213`. With a copy at `private_evidence/ambiguous-data-engineer-pune.json`, the tests
check it against this value and recompute the figures.

Salary and vacancy data: [The Adzuna API](https://www.adzuna.co.uk/).
