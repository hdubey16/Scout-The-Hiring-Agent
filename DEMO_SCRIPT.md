# Demo script (2–3 minutes)

**Before you start:** `.env` filled in, `ADZUNA_CACHE=1`, and run the ambiguous example once
beforehand so the API responses are cached. Then a slow network or rate limit can't spoil
the live run. Have `docs/graph.md` open in a Markdown preview, plus an editor and a terminal.

---

**1. The graph (20 s)**: open `docs/graph.md`.
> "This is the compiled LangGraph, exported straight from the code. There are two dotted
> decision points. After `intake`: do I need to ask the user something? After
> `collect_postings`: do I have enough evidence, or should I broaden and fetch again, at most
> twice? The `compute_stats` → `analyze_batch` fan-out is a `Send` map-reduce for skill
> extraction."

**2. The state (20 s)**: open `backend/src/scout/state.py`.
> "One typed state. Every field is documented. The interesting ones are the reducers:
> `postings` uses my own dedupe reducer, merging by Adzuna id and then by normalised
> title + company + location to catch cross-posts. `batch_results` uses `operator.add`, so
> parallel batches can all append."

**3. Clarify and resume (25 s)**: open `backend/src/scout/nodes/intake.py`, scroll to `clarify`.
> "Questions are generated in `intake`. This node only calls `interrupt()`. That matters
> because LangGraph re-runs a node from the top when it resumes, so an LLM call here would
> run twice. The checkpointer is SQLite, so I can resume even after restarting the process."

**4. The tool (20 s)**: open `backend/src/scout/tools/adzuna.py` at `@tool("search_jobs", ...)`.
> "It's a real `@tool` bound to the model, and the model decides the queries. Note
> `response_format="content_and_artifact"`: the model gets a one-line summary, and the 50
> postings ride along as the artifact. Retries honour `Retry-After`, there's a throttle and a
> 24-hour cache, and errors come back as text instead of crashing."

**5. Python vs LLM (15 s)**: show `backend/src/scout/analysis/salary.py`, then `validate.py`.
> "Every number is computed here in plain Python with unit tests: predicted salaries
> excluded, periods annualised, outliers dropped. The writer LLM only sees these facts, and
> this validator rejects any number in its prose that doesn't trace back to them."

**6. Live run (40 s)**: in the terminal:
```bash
python -m scout.cli "Engineer, Texas"
```
> "It's ambiguous, so it pauses with targeted questions." Answer `Software engineer` and
> `Whole state`. "Same thread_id, resumed. Now you can watch the nodes stream: fetch, collect,
> stats, the parallel batches, the brief."

**7. The brief (25 s)**: scroll the printed brief, then open `postings.csv` from the output
folder.
> "Outlook label with a one-line reason. Every insight has a confidence tag and the number of
> postings behind it, and those tags are recomputed by a rule, not trusted from the model.
> Run notes list my answers, counts, assumptions and any API errors. The CSV next to it means
> any number can be traced back to real postings."

**8. One honest limitation (10 s)**
> "Adzuna only shows demand, and descriptions are truncated to about 500 characters. So skill
> shares are lower bounds, and 'Hard to fill' is a demand-side proxy, not a measured
> shortage. The README says this plainly, and a licensed full-text source is the first thing
> I'd add."
