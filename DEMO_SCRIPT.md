# Demo script (2–3 minutes)

**Before you start:**
- Real keys in `.env`, `ADZUNA_CACHE=1`, and the production build running:
  `cd frontend && npm run build && cd .. && uvicorn api.main:app --app-dir backend --port 8000`.
- Run "Engineer, Texas" once beforehand so its Adzuna responses are cached, then set
  `ADZUNA_CACHE_ONLY=1`. The live demo then can't be spoiled by a slow network or the
  25-calls-a-day limit.
- No keys at all? `python backend/scripts/e2e_server.py --port 8000` runs the same UI with a
  fake LLM and fake postings (say so if you use it).
- Open http://localhost:8000 in light mode, with the editor open beside it.

---

**1. Start a scout and watch the graph (30 s).** Type "Engineer, Texas", then Start scouting.
> "On the right is the actual compiled LangGraph, drawn from `/api/graph`. Dashed edges are
> the conditional ones. The node that's running pulses, and the counters tick as postings
> arrive. On the left, the mission log streams events in plain English over Server-Sent Events."

**2. The pause and the resume (25 s).** The clarify node turns amber and the card slides in.
> "'Engineer' could mean four disciplines, so the agent paused with `interrupt()`. It's not
> polling: the run is checkpointed in SQLite and the server is idle." Click **software**,
> type "Whole state", Continue. "That's `Command(resume=...)` on the same thread id. If I
> refreshed now, the page would rebuild itself from the checkpoint."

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

**4. The dossier (35 s).** Back in the browser, the run has finished.
> "The outlook stamp comes from a deterministic rule, not the model. Each insight shows a
> confidence pill (shape and text, not just colour) and how many postings it rests on." Click
> **Show evidence**: "These are the actual postings, with links to Adzuna." Scroll to **Run
> notes**: "My answers, every assumption, any API errors. Honesty is part of the product."

**5. Dark mode (10 s).** Theme toggle → Dark.
> "Same tokens, and both themes are AA-checked by a test."

**6. One honest limitation (10 s).**
> "Adzuna shows demand only, and descriptions are cut at about 500 characters. So skill shares
> are lower bounds and 'Hard to fill' is a demand-side proxy, not a measured shortage. A
> licensed full-text source is the first thing I'd add."
