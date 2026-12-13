# Talent Market Scout: write-up

> **DRAFT. Rewrite this in your own voice before submitting.** It is a scaffold of the points
> worth making, not final prose.

## Architecture

I built the agent as a LangGraph `StateGraph` over one typed state (`AgentState`). Every field
is documented, and the list fields use reducers so that nodes only return what changed. The
graph has three phases. **Understand:** `intake` reads the request and decides whether to ask
anything. **Gather:** a tool-calling agent searches Adzuna, a collector dedupes and filters,
and a router decides whether to broaden. **Analyse and write:** Python computes the
statistics, parallel `Send` tasks extract skills in batches of 50, a rule assigns the hiring
outlook, and the LLM writes the brief.

The main design choice was a strict split: **the LLM does language, Python does numbers.**
The model interprets requests, picks searches, reads skills out of text and writes prose. It
never computes a statistic. The brief writer sees only computed facts, and a validator checks
every number it writes against them, so a hallucinated figure gets a retry and is then dropped.
Confidence tags and the outlook label are recomputed by deterministic rules, not trusted from
the model.

The `search_jobs` tool uses LangChain's content-and-artifact format: the model sees a
one-line summary per call, and the postings travel beside the conversation. That keeps the
context small even with hundreds of postings.

## Human-in-the-loop

The agent can pause in two places. The first is clarification: if the role or location is
ambiguous ("Engineer, Texas"), `intake` writes 1–3 targeted questions and the next node,
`clarify`, calls `interrupt()`. The run is checkpointed. In the web app the clarify node glows
on the live graph map and a question card slides in; in the CLI the questions are printed.
`Command(resume=answers)` on the same `thread_id` continues it. The second, optional pause is
plan approval, which lets a user edit the search before any API calls.

One caveat shaped the design. When a run resumes, LangGraph re-executes the interrupted node
from its first line. If question generation and `interrupt()` lived in the same node, the LLM
would be called twice and might ask different questions. So `intake` thinks and `clarify` only
pauses. Vague answers ("idk") get one more round; after two rounds the agent proceeds with the
most common interpretation and records that as an assumption in the brief. I used a SQLite
checkpointer, so a paused run survives a restart: the CLI resumes it with `--thread-id`, and
the web app rebuilds the page from a snapshot of the checkpoint after a refresh, even if the
server itself restarted.

## Failure modes

- **Skills are under-counted.** Adzuna truncates descriptions to about 500 characters, so
  skills listed later in an ad are invisible. Shares are lower bounds.
- **"Hard to fill" is a proxy.** Adzuna shows demand, not candidate supply. The outlook uses
  demand, employer concentration, pay spread and how hard the search was.
- **Salary periods can be misread.** Without a text cue ("per hour", "LPA"), I classify by
  per-currency plausibility bands, which can confuse a high day rate with a monthly wage. I
  exclude Adzuna's own salary estimates, drop outliers, and refuse to report a median below
  five disclosed salaries.
- **Relevance is title-based.** Unusual titles can be missed. The LLM catches the opposite
  error (wrong-discipline postings) during extraction.
- **Thin markets.** Small cities trigger up to two broadenings. The brief says so, and
  confidence drops to Low once the location is widened.
- **External failures** (429s, timeouts, bad keys) are retried, throttled and cached, and the
  tool returns an error summary rather than crashing. The brief lists every error in its run
  notes.

## What's next

1. Full job descriptions from a licensed source, for complete skill extraction.
2. Supply-side data (candidate profiles, applications per posting) to replace the scarcity
   proxy.
3. Dated FX rates, to report pay in the client's currency honestly.
4. An evaluation set: hand-labelled briefs to measure relevance precision, skill recall and
   validator catch rate across many role/location pairs.
5. A shared cache layer (e.g. Redis) and scheduled refresh for popular queries.
6. Multi-location comparisons ("Bangalore vs Pune vs Hyderabad") reusing the same graph per
   location with `Send`.
