# Talent Market Scout: write-up

> Draft: edit in your own words before submitting.

**Architecture.** One LangGraph `StateGraph` with a typed state: intake → (clarify) → plan →
tool-calling fetch loop → collect → (broaden, max 2) → stats → parallel skill batches via
`Send` → outlook → brief. The LLM handles language (reading requests, choosing searches,
reading skills, writing prose); Python computes every number, and a validator rejects any
number in the brief that isn't in the computed stats.

**Human-in-the-loop.** If the request is ambiguous ("Engineer, Texas"), `intake` writes 1–3
questions and a separate `clarify` node calls `interrupt()`. The run is saved by a SQLite
checkpointer and resumes on the same thread with `Command(resume=answers)`, from the CLI or
the web app, even after a restart. The questions are written in a separate node from the
pause because LangGraph re-runs a node from the top on resume. An optional second pause
lets the user edit the search plan.

**Failure modes.** Adzuna descriptions are cut at about 500 characters, so skill counts are
lower bounds. Adzuna shows demand only, so "Hard to fill" is a proxy. Salary periods are
guessed when the text doesn't say. Relevance is title-based. API errors and bad LLM output
are retried, then logged in the brief's run notes instead of crashing the run.

**What's next.** Full job descriptions from a licensed source, candidate-supply data, real
exchange rates, an evaluation set, and side-by-side location comparisons.
