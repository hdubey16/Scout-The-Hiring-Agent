# Demo script (2–3 minutes)

**Before you start:**
- Real keys in `.env`, `ADZUNA_CACHE=1`, and the production build running:
  `cd frontend && npm run build && cd .. && uvicorn api.main:app --app-dir backend --port 8000`.
- Run "Engineer, Texas" once beforehand so its Adzuna responses are cached, then set
  `ADZUNA_CACHE_ONLY=1`. The live demo then can't be spoiled by a slow network or the
  25-calls-a-day limit.
- Open http://localhost:8000, with `docs/graph.md` (Markdown preview) and the editor beside it.

---

**1. The graph (25 s).** Open `docs/graph.md`.
> "This diagram is exported from the compiled LangGraph. The dotted edges are the routing
> decisions: after `intake`, ask the user or skip; after `collect_postings`, enough postings or
> broaden and fetch again, at most twice. The fan-out to `analyze_batch` is LangGraph's `Send`
> API, so large result sets are analysed in parallel batches."

**2. Start a scout, pause and resume (35 s).** In the browser, enter Role "Engineer" and Location "Texas", then
Start scouting.
> "'Engineer' could mean several disciplines, so the agent paused with `interrupt()`. The run is
> checkpointed in SQLite and the server is idle." Type "Software engineer" and "Whole state",
> Continue. "That's `Command(resume=...)` on the same thread id. If I refreshed now, the page
> would rebuild itself from the checkpoint." The status line names the step running now.

**3. The code, briefly (45 s).**
- `backend/src/scout/state.py`: "One typed state, every field documented. `postings` uses
  my dedupe reducer: Adzuna id, then title + company + location, then the same ad text across
  cities. `batch_results` uses `operator.add`, so parallel `Send` batches can all append."
- `backend/src/scout/nodes/intake.py`, scroll to `clarify`: "Questions are written in
  `intake`. This node only calls `interrupt()`, because LangGraph re-runs a node from the
  top on resume, and an LLM call here would run twice."
- `backend/src/scout/tools/adzuna.py` at `@tool`: "A real tool bound to the model, and the
  model picks the queries. `content_and_artifact` means the model sees a one-line summary
  while the 50 postings travel beside the conversation."
- `backend/src/scout/analysis/salary.py`, then `validate.py`: "Every number is plain Python
  with unit tests. The LLM only writes prose, and this validator rejects any number it can't
  trace back to the computed stats."

**4. The brief (35 s).** Back in the browser, the run has finished.
> "The outlook label comes from a deterministic rule, not the model. Each insight shows a
> confidence tag and how many postings it rests on." Scroll to **Run notes**: "My answers,
> how many postings were analysed, and every assumption." Then in a terminal:
> `python backend/scripts/verify_brief.py backend/outputs/<thread_id>` — "an independent
> script recomputes every number from the exported postings and checks the brief."

**5. One honest limitation (10 s).**
> "Adzuna shows demand only, and descriptions are cut at about 500 characters. So skill shares
> are lower bounds and 'Hard to fill' is a demand-side proxy, not a measured shortage. A
> licensed full-text source is the first thing I'd add."
