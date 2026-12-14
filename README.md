# Talent Market Scout

**Live demo:** https://scout-the-hiring-agent.vercel.app (the free API host sleeps when idle;
the first request can take about a minute).

A LangGraph agent that turns a hiring request ("Data Analyst, Bangalore") into an
evidence-backed **talent market brief**. It covers how many relevant jobs are open and who is
hiring, what they pay, which skills employers want most, and how hard the role will be to hire.
If the request is ambiguous, it pauses to ask 1–3 questions. It fetches live postings from the
Adzuna API through a tool the model drives, computes every statistic in plain Python, and has an
LLM write the prose under a validator that rejects any number it cannot trace back to the data.
A minimal web app handles the pause: enter a request, answer the clarifying questions (or
approve the search plan), and read the brief.

| Light | Dark |
|---|---|
| ![Request](docs/screenshots/home-light.png) | ![Request](docs/screenshots/home-dark.png) |
| ![Clarifying pause](docs/screenshots/clarify-light.png) | ![Clarifying pause](docs/screenshots/clarify-dark.png) |
| ![Plan approval](docs/screenshots/plan-approval-light.png) | ![Plan approval](docs/screenshots/plan-approval-dark.png) |
| ![Brief](docs/screenshots/brief-light.png) | ![Brief](docs/screenshots/brief-dark.png) |

The screenshots were captured by Playwright against the test server (fake LLM and fake
postings), so the numbers in them are synthetic. The real-API sample briefs are in `samples/`.

**Example brief:** see [`samples/`](samples/) for two full briefs generated with the real APIs
(each with `brief.md`, `brief.json`, `postings.csv`, `questions.json` and `run_log.txt`).
They were generated with the earlier LLM provider (Sarvam), before the switch to Gemini and
before the `skills.csv` / annualised-pay export existed; regenerate them with
`python backend/scripts/generate_samples.py` once the Gemini quota allows.

Excerpt from the real Bangalore sample (generated, not hand-written):

> # Talent Market Brief: Data Analyst, Bangalore
>
> ## Summary
>
> There are 27 relevant Data Analyst postings in Bangalore, with 85% posted in the last 14 days and 24 distinct employers. Only 1 salary was disclosed, so pay benchmarks are unavailable. Business Intelligence is the most requested skill, appearing in 4 postings.
>
> ## Hiring outlook
>
> **Favourable**: Favourable because demand is low with 27 relevant postings and competition is low across 24 employers, with no strong sign of a hiring squeeze.
>
> ## Key insights
>
> | Insight | Category | Confidence | Postings |
> |---|---|---|---|
> | Demand is low with 27 relevant postings and 24 distinct employers, indicating limited competition. | competition | Medium | 27 |
> | 85% of postings were posted in the last 14 days, showing recent and active demand. | demand | Medium | 27 |
> | Business Intelligence is the top skill, requested in 4 postings (14.81% share). | skills | Low | 4 |
> | Data Analytics appears in 3 postings (11.11% share), making it the second most common skill. | skills | Low | 3 |
> | Only 1 salary was disclosed out of 27 postings, so compensation data is insufficient to assess pay levels. | compensation | Low | 1 |
> | The top employer, Target, accounts for 7.41% of postings with 2 listings, and no employer dominates the market. | competition | Low | 2 |

---

## What it does

You give it a role and a location (optionally seniority, work mode and currency). The agent asks
1–3 clarifying questions if the request is ambiguous, plans a search (optionally pausing for you
to approve or edit the plan), fetches real postings from Adzuna through a model-driven tool call,
broadens the search at most twice if there are too few, analyses the postings in parallel batches,
and writes a structured market brief (JSON + Markdown): summary, insights with confidence tags and
posting counts, recommendations (title, salary band, lead skills), a hiring outlook, and run notes.

## Architecture

```mermaid
graph TD;
  START([start]) --> intake
  intake -. "unclear and rounds < 2" .-> clarify
  intake -. "clear, or cap reached" .-> plan_search
  clarify -- "interrupt() / Command(resume)" --> intake
  plan_search -. "plan_approval" .-> approve_plan
  approve_plan -- "interrupt()" --> fetch_agent
  plan_search -. "no approval asked" .-> fetch_agent
  fetch_agent -. "tool calls" .-> tools["tools (ToolNode: search_jobs)"]
  tools --> fetch_agent
  fetch_agent -. "no tool calls" .-> collect_postings
  collect_postings -. "relevant < 30 and rounds < 3" .-> broaden
  broaden --> fetch_agent
  collect_postings -. "enough, or retries used up" .-> compute_stats
  compute_stats -. "Send x N batches" .-> analyze_batch
  analyze_batch --> merge_skills
  merge_skills --> assess_outlook --> write_brief --> render_markdown --> save_preferences --> END([end])
```

Plan approval is chosen per run (`plan_approval` in the input state; `--approve-plan`, the
web toggle, or `PLAN_APPROVAL=1`), and a conditional edge decides whether to pause.
[`docs/graph.md`](docs/graph.md) holds the diagram generated from the compiled graph with
`get_graph().draw_mermaid()`.

**Web layer:** `backend/api/` wraps the compiled graph in FastAPI. It never re-implements graph
logic. A run executes as a background `graph.astream(stream_mode=["updates", "custom",
"tasks"])` task. One adapter (`api/events.py`) turns those chunks into Server-Sent Events,
and the React app in `frontend/` renders them.

```
Browser (React)  --POST /api/runs-->  FastAPI  --astream-->  LangGraph (+ SQLite checkpointer)
     ^                                  |  events.py: tasks/updates/custom -> SSE events
     +------ GET /api/runs/{id}/events (SSE, Last-Event-ID) <----+
```

**The division of labour:** the LLM handles language (reading the request, writing questions,
choosing searches, reading skills out of text, spotting synonyms, writing prose). Python
handles numbers (relevance, dedupe, statistics, salary normalisation, outlook, confidence)
and checks the LLM's output.

### Nodes

| Node | LLM? | What it does |
|---|---|---|
| `intake` | yes | Parses the request into `ParsedRequest`, judges ambiguity, writes 0–3 questions, applies saved preferences. On re-entry, merges the answers. After 2 rounds, records assumptions and proceeds. |
| `route_after_intake` | no | Conditional edge: `clarify` if there are questions and `clarify_rounds < 2`, else `plan_search`. |
| `clarify` | no | Only calls `interrupt({...questions})`, then stores the answers as `QA` items. No side effects before the interrupt, because LangGraph re-runs the node from the top on resume. |
| `plan_search` | yes | Builds the `SearchPlan` (title variants, local spellings, exclude keywords). Python pins the country and caps the variants. |
| `approve_plan` | no | Optional second pause: approve, or send edits that are validated into `SearchPlan`. |
| `fetch_agent` | yes | Chat model with `search_jobs` bound. **The model chooses queries and pages.** Python caps calls at 12 per round and stops at the target. If the model can't act, it seeds one search per variant. |
| `tools` | no | Prebuilt `ToolNode` that runs the model's tool calls. |
| `collect_postings` | no | Moves tool artifacts into state, dedupes, applies the deterministic relevance filter, and counts rounds. |
| `route_after_fetch` | no | Conditional edge: `broaden` if relevant < `MIN_RELEVANT` and rounds < 3, else `compute_stats`. It skips broadening for unsupported countries or when every API call failed. |
| `broaden` | small | Round 2 adds synonym titles (LLM + deterministic) and drops `title_only`. Round 3 widens the location (city → region from Adzuna's own `area` data, or a 50 km radius; region → country) and extends the age limit to 60 days. Clears `messages`. |
| `compute_stats` | no | `MarketStats`: demand, recency, employers, salary (Section 9 rules). |
| `fan_out_batches` | no | Conditional edge returning one `Send("analyze_batch", …)` per 50 postings. |
| `analyze_batch` | yes | Extracts skills as written for one batch; drops unknown ids and logs missing ones. A failed batch returns empty. |
| `merge_skills` | small | Alias map, then validated LLM synonym merges, then **unique postings per skill**. Excludes postings the LLM flags as off-role and recomputes stats. |
| `route_after_analysis` | no | Conditional edge: the same "enough postings?" test, re-run on the count *after* the LLM relevance check. `broaden` if it fell below `MIN_RELEVANT` and a retry is left (shared cap), else `assess_outlook`. The next pass analyses only postings the LLM has not read. |
| `assess_outlook` | no | Deterministic Favourable / Competitive / Hard-to-fill rule. |
| `write_brief` | yes | The LLM sees only computed facts. Python validates every number, recomputes confidence, and fills the outlook label, salary band, evidence ids and run notes. |
| `render_markdown` | no | Writes `brief.md`, `brief.json`, `postings.csv` (with each posting's detected pay period and annual value) and `skills.csv` (canonical skills per posting) to `backend/outputs/<thread_id>/`. |
| `save_preferences` | no | Writes currency and last location to the Store under `("preferences", user_id)`. |

### State (`backend/src/scout/state.py`)

| Field | Type / reducer | Purpose |
|---|---|---|
| `raw_request` | `str` | The user's original text, never modified |
| `request` | `ParsedRequest` | Structured request; rewritten by every intake pass |
| `pending_questions` | `list[str]` | Questions for `clarify`; empty means don't pause |
| `clarifications` | `list[QA]`, `operator.add` | Every question and answer (feeds run notes) |
| `clarify_rounds` | `int` | Pauses so far, capped at 2 |
| `search_plan` | `SearchPlan` | What to search; `broaden` rewrites it |
| `plan_approved` | `bool` | Set by the optional approval pause |
| `messages` | `add_messages` | Fetch-agent chat only; cleared each round |
| `postings` | custom `dedupe_postings` | Unique postings: merged by Adzuna id, then by normalised title + company + location, then by company + title + first 200 characters of the ad (the same ad posted in many cities) |
| `total_fetched` | `int` | Raw results before dedupe |
| `market_counts` | `dict`, `max_merge` | Adzuna's market-wide `count` per query (signal only) |
| `relevant_count` | `int` | Postings passing the relevance filter |
| `fetch_attempts` | `int` | Fetch rounds (1 + up to 2 broadenings) |
| `broaden_log` | `list[str]`, `operator.add` | Each broadening step, readable |
| `location_broadened` | `bool` | True once the search left the requested location (forces Low confidence) |
| `stats` | `MarketStats` | Deterministic statistics |
| `batch_results` | `list[BatchSkills]`, `operator.add` | Parallel per-batch extraction results |
| `skills` | `list[SkillCount]` | Canonical skills, unique postings each, top 20 |
| `posting_skills` | `dict[str, list[str]]` | Canonical skills per relevant posting (exported as `skills.csv`) |
| `outlook_signals` | `OutlookSignals` | Outlook inputs, the rules that fired, label and reason |
| `brief` / `brief_markdown` / `output_dir` | | Final outputs |
| `assumptions` / `errors` | `list[str]`, `operator.add` | Everything assumed or that went wrong (shown in run notes) |
| `user_id` / `thread_id` | `str` | Store key / output folder name |

---

## Setup (about 5 minutes)

```bash
cd talent-market-scout
python3.12 -m venv .venv && source .venv/bin/activate    # Python 3.11+
pip install -r requirements.txt                          # pinned, tested versions
cp .env.example .env                                     # then fill in the keys below
```

- **Gemini key:** create one at <https://aistudio.google.com/apikey> and set `GOOGLE_API_KEY`
  (the default model is `gemini-3.5-flash`).
- **Adzuna keys (free):** register at <https://developer.adzuna.com>, create an app, and set
  `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
- Check the model works: `python backend/scripts/smoke_llm.py` (plain prompt, tool call, structured output).

Node.js 20.19+ (or 22.12+) is needed for the web app: `cd frontend && npm ci`.

## How to run

```bash
# CLI
python -m scout.cli "Data Analyst, Bangalore"                 # interactive
python -m scout.cli "Engineer, Texas" --non-interactive "Software engineer|Whole state"
python -m scout.cli "Data Analyst, Pune" --approve-plan --user-id alice --currency USD
python -m scout.cli --thread-id <id>                          # resume a paused run after a restart

# Web app, dev mode (two terminals): API on :8000, Vite on :5173 (proxies /api)
uvicorn api.main:app --app-dir backend --reload --port 8000
cd frontend && npm run dev                                    # open http://localhost:5173

# Web app, production build served by FastAPI as one service
cd frontend && npm run build && cd .. && uvicorn api.main:app --app-dir backend --port 8000

# Samples, checks and tests
python backend/scripts/generate_samples.py                    # regenerate samples (real APIs)
python backend/scripts/verify_brief.py samples/*/             # recompute each brief's numbers
make check     # format, lint, types, dead code, all unit tests, history secret scan, verify
make e2e       # build the frontend, then Playwright end-to-end (both themes)
```

Missing or bad keys produce a one-line `Configuration error: ...` and exit code 2, never a
stack trace.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` / `LLM_MODEL` | `gemini` / `gemini-3.5-flash` | `gemini`, `openai`, `anthropic` or `sarvam` (Anthropic needs `pip install langchain-anthropic`) |
| `GOOGLE_API_KEY` | none | Gemini key (`GEMINI_API_KEY` also accepted) |
| `SARVAM_CLIENT` | `sarvam_native` | Only for `LLM_PROVIDER=sarvam`: `sarvam_openai` uses Sarvam's OpenAI-compatible endpoint |
| `LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` | empty | Fallback model after validation retries or provider errors |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | none | Adzuna credentials |
| `ADZUNA_CACHE` | `1` | Disk cache in `.cache/adzuna/` with a 24h TTL (protects the free-tier limits) |
| `ADZUNA_MIN_INTERVAL` | `1.5` | Seconds between live API calls |
| `ADZUNA_CACHE_ONLY` | `0` | `1` serves only cached responses and never spends a call (demo rehearsal); misses appear as errors |
| `MAX_TOOL_CALLS_PER_ROUND` / `MAX_PAGES_PER_VARIANT` | `12` / `5` | API budget per fetch round and per query. The samples were generated with `4` / `2` for a 25-call/day key |
| `MIN_RELEVANT` | `30` | Relevant postings needed before broadening stops |
| `BATCH_SIZE` | `50` | Postings per skill-extraction batch |
| `PLAN_APPROVAL` | `0` | `1` makes the CLI pause for plan approval by default |
| `SCOUT_STATE_DIR` / `SCOUT_OUTPUT_DIR` | `backend/.scout`, `backend/outputs` | Checkpoints and Store / brief files |
| `SCOUT_FRONTEND_DIST` | `frontend/dist` | Built React app that FastAPI serves |

Fixed thresholds live in [`backend/src/scout/config.py`](backend/src/scout/config.py): 12 tool calls per
round, 5 pages per query, 2 clarification rounds, 3 fetch rounds, salary period bands per
currency, 1.5×IQR outliers, `n ≥ 5` for salary stats, and the confidence and outlook thresholds
below.

### How confidence works

| Level | Rule (applied in Python; the LLM's own label is overwritten) |
|---|---|
| High | ≥ 50 postings behind the insight. Pay insights also need ≥ 30 disclosed salaries and a spread (p75 − p25) / median ≤ 0.6 |
| Medium | 15–49 postings, or a high count whose pay evidence is dispersed |
| Low | < 15 postings, too few disclosed salaries, or any search widened beyond the requested location |

**Why these numbers:** at 50 postings, a share such as "40% ask for SQL" has a sampling error
of about ±7 points, which is good enough to act on. Below 15, one posting moves a share by more
than 6 points. Thirty disclosed salaries give a stable median. A broadened location means the
evidence describes a different market from the one requested, so it can never be High.

### Hiring outlook rule

| Signal | Definition |
|---|---|
| demand | high if ≥ 80 relevant postings and ≥ 40% posted in the last 14 days; low if < 30 |
| competition | high if ≥ 25 distinct employers and the top employer holds ≤ 15% |
| pay pressure | high if the disclosed pay spread is ≥ 0.6 of the median; unknown without salary data |
| specialised | the top 3 skills each appear in ≥ 50% of postings, or < 30 postings |

**Hard to fill:** high demand + high pay pressure, *or* broadening required + specialised.
**Competitive:** high demand + high competition. **Favourable:** otherwise. Adzuna shows only
**demand** (open postings). Talent supply is not observed, so scarcity is a proxy.

---

## Design decisions

1. **The LLM handles language; Python handles numbers.** Every statistic comes from
   `analysis/*.py` with unit tests. The writer LLM gets only computed facts, never raw
   postings. `validate.py` extracts every number from the prose and accepts it only if it
   matches a computed value (allowing rounding, %, k, M, lakh and crore). Otherwise the node
   retries once with the bad numbers listed, then drops the insight and logs it.
2. **Content + artifact tool output.** `search_jobs` returns a one-line summary to the model
   (market count, results, how many are new) and the full postings as `ToolMessage.artifact`.
   `collect_postings` moves artifacts into state. Hundreds of postings never enter the
   context window, and the model still has what it needs to decide whether to paginate.
   `InjectedState` lets the tool compute "new" without exposing state to the model.
3. **A separate clarify node.** LangGraph re-executes a node from the top on resume, so an LLM
   call before `interrupt()` in the same node would run twice. `intake` thinks and `clarify`
   only pauses. A SQLite checkpointer makes `--thread-id` resume work after a process restart
   and lets the web app restore a run after a page refresh or server restart.
4. **Structured output.** Every LLM output goes through `llm.structured_call`:
   `with_structured_output(schema, method="function_calling", include_raw=True)`. With
   `include_raw`, a validation failure comes back as data, not an exception, so the helper can
   feed the error back to the model (2 retries), then try the fallback model, then return
   `None` so the node degrades gracefully. A rate-limit / quota error is not retried on the
   same model (that only burns time and quota); it goes straight to the fallback model.
   Free text is never regex-parsed into structure. The
   validator only checks numbers inside prose the LLM wrote for humans.
5. **`.with_fallbacks()` only on the fetch agent.** It catches provider *exceptions* (outage,
   429) and replays the same input on the fallback model. Structured calls use the manual loop
   above instead, because a schema-validation failure isn't an exception and `with_fallbacks`
   would never trigger on it.
6. **Deterministic guards around agent freedom.** The model chooses queries, but Python owns
   the call budget, the page cap, the relevance filter, the broadening order and the outlook
   label. If the model returns no tool calls on its first turn (or errors), one page-1 search
   per plan variant is seeded so a provider hiccup doesn't produce an empty brief. This is
   logged in run notes.
7. **Evidence ids are picked by Python.** The writer never sees postings, so it can't cite
   them. Python attaches up to 5 backing posting ids per insight (postings mentioning the
   skill, with disclosed pay, from the named employer, or the most recent).

### Deviations from the build prompt (and why)

- **oxlint instead of ESLint:** `typescript-eslint` supports TypeScript up to 6.0 and this
  project uses TypeScript 7, so the frontend is linted with oxlint (no-unused-vars, React
  hooks, no-console) plus strict `tsc`, `knip` for dead code and Prettier.
- **detect-secrets instead of gitleaks:** gitleaks needs a system install; detect-secrets (a pip
  dev tool) scans a dump of every commit's diff (`backend/scripts/scan_secrets.sh`).

- **A third dedupe key.** In a real Texas run, one employer posted an identical ad in 12
  cities, which inflated skill and salary counts (64 "postings" were 43 distinct ads). Same
  company + title + opening text now counts once. Demand counts are therefore conservative:
  one ad listed in 12 cities counts as one opening.
- **Lessons from live LLM runs (with Sarvam, the earlier provider)** (each has a regression test): the model leaves out
  optional fields, so fields that matter (`skills`, `country_code`, `location_scope`) are
  required. It sometimes sends the string `"null"`, which is coerced to a real null in tool
  arguments, the request and saved preferences. It mangled 10-digit posting ids, so batches
  use short local ids (`p0`..`p49`) that Python maps back. Generic words ("data",
  "engineering") are dropped by a documented stoplist.
- **One request per thread.** Running a new request on a `thread_id` that already holds a run
  is refused; otherwise it would silently inherit the old run's answers.

- **Routers don't write assumptions.** A conditional-edge function can't update state, so the
  node just before each router (`intake`, `collect_postings`) records the "proceeding with
  assumptions" and "evidence is thin" notes. The routers stay pure and unit-tested.
- **Broadening is skipped** when the country is unsupported or every API call in the round
  failed. More calls cannot help, and they would burn the rate limit.
- **Checkpoint serializer allowlist.** LangGraph 1.3 warns when deserializing unregistered
  types from a checkpoint and says it will block them. `graph.SERDE` registers every Pydantic
  class in `scout.schemas` explicitly, which keeps state typed.
- **The LLM writes `BriefDraft`, not `MarketBrief`.** The outlook label, salary band, evidence
  ids, stats tables and `run_notes` are filled in Python, so the LLM can't get them wrong.
- **Extra fields:** state `total_fetched`, `market_counts`, `location_broadened`, `output_dir`
  and `thread_id`; `SearchPlan.location_variants`, `title_only` and `distance_km`;
  `Posting.relevant` and `relevance_reason`; `Recommendations.next_steps` (used for the
  zero-data path); `MarketBrief.stats` and `top_skills` (for the snapshot tables).
- **Tests use a custom `ScriptedModel`** (`backend/tests/fakes.py`) instead of `GenericFakeChatModel`,
  because the built-in fakes don't implement `bind_tools`, which both structured output and
  the tool loop need. It answers according to which schema is bound, and it goes through
  LangChain's real `PydanticToolsParser` path.
- **Plan approval is a state flag + conditional edge** rather than being chosen when the graph
  is built, so one compiled graph serves all web requests and resumes correctly after a restart.
- **The API streams with `tasks` as well as `updates` and `custom`.** `tasks` gives node start
  and end (so the map can pulse the active node and show durations); `updates` carries
  counters and interrupts; `custom` carries progress messages.
- **SSE streams close on pause** (see Stream protocol). Holding a connection open while a
  person thinks wastes a socket, and Starlette's test client can't consume endless streams.
- **The web API uses the async SQLite checkpointer but the sync SQLite Store.** The nodes are
  sync and call the Store from worker threads, where the async store's transactions clash
  ("cannot start a transaction within a transaction"). Web runs use their own checkpoint
  file (`checkpoints-async.sqlite`), so CLI and web threads are separate.
- **Frontend API types are hand-written** in one file (`src/api/types.ts`). The routes return
  plain dicts, so OpenAPI has no response schemas to generate from. The Playwright test
  checks the types against the real server.
- **shadcn/ui components are written by hand** on Radix primitives (shadcn is copy-in code,
  not a dependency), styled only with the design tokens.
- **No Streamlit:** the earlier Streamlit UI was replaced by the React app, as the updated
  brief requires.

## Web app

### API (`backend/api/main.py`)

| Method & path | Purpose |
|---|---|
| `POST /api/runs` | `{request, seniority?, work_mode?, currency?, plan_approval, user_id}` → `{thread_id}`. Starts a background run. 503 with a readable message if keys are missing |
| `GET /api/runs/{id}/events` | Server-Sent Events. Supports `Last-Event-ID` (or `?after=N`) to replay missed events |
| `POST /api/runs/{id}/resume` | `{answers: [...]}` for clarify, `{approve: true}` or `{plan: {...}}` for plan approval. 409 if the run isn't paused, 422 for invalid edits |
| `POST /api/runs/{id}/retry` | Continue a failed run from its last checkpoint |
| `GET /api/runs/{id}` | Snapshot from the checkpointer: status, pending pause, counters, visited nodes, Q&A, brief, relevant postings |
| `GET /api/runs/{id}/brief.pdf` · `.json` · `.md` · `.csv` | Downloads (PDF rendered on request) |
| `GET /api/health` | Whether the LLM and Adzuna keys are configured (never the keys) |
| `GET /api/graph` | The compiled LangGraph (`graph.get_graph()`) as nodes and edges, with conditional edges flagged; drawn by the UI's graph map |

**Events** (JSON in each SSE `data` field, with an increasing `id` and a server timestamp):
`node_start`, `node_end` (plain-language summary and duration), `progress` (emitted inside
nodes and the tool via LangGraph's stream writer: pages fetched, broadening, batches, skill
merge), `counters`, `interrupt` (`{pause: {type: "clarify" | "approve_plan", ...}}`),
`brief_ready`, `error` (with a `recoverable` flag), and `done`.

**Stream protocol:** each SSE stream covers one leg of a run and closes when the run pauses,
finishes or fails. After the user answers, the browser opens a new stream from its last event
id. A per-run in-memory buffer replays anything missed. After a server restart the buffer is
gone, but the snapshot endpoint rebuilds status, the pending question and the brief from the
SQLite checkpoint, and resume still works on the same `thread_id` (tested).

### Frontend (`frontend/`)

A minimal UI that shows only what the assessment asks for. React 19 + TypeScript (strict) +
Vite, Tailwind v4, Radix primitives, Framer Motion and TanStack Query.

- **Request:** role and location, plus optional seniority, work mode and currency, and a
  switch for the plan-approval pause.
- **While running:** a one-line status naming the current step, any error, the clarify card
  (the agent's 1–3 questions, one answer field each, Continue) and, when enabled, the plan
  editor (title variants, location, date range, target postings).
- **Brief:** exactly five sections in order: Summary, Insights (confidence tag and postings
  behind each), Recommendations (job title, salary band, lead skills), Hiring outlook (label
  and reason) and Run notes (exactly what the brief asks for: questions and answers, postings
  analysed, and assumptions, with the thin-evidence note highlighted). The **LangGraph graph** is drawn from `GET /api/graph` (so it cannot drift from the code)
  and lit up by the run's events: live beside the pause cards while running, then below the
  brief as the path the run took (dashed = routing decisions; a compact stepper on phones).
  Insights opens with a
  market snapshot of the Step 4 numbers. Then PDF, JSON and Markdown downloads (the PDF is
  built on request from `brief.json` with fpdf2 and a bundled DejaVu font, so ₹ and accents print). The UI shows the
  backend's values as returned; fetch counts, broadening steps and errors stay in `brief.json`
  and the Markdown for verification.
- **Theme:** light / dark / system toggle, remembered, with no flash of the wrong theme.
- **One SSE hook** (`src/api/useRunStream.ts`) and a pure reducer (`src/api/runReducer.ts`)
  handle snapshot restore, replay, de-duplication by event id, and reconnect with backoff, so
  a refresh mid-run or while paused restores the run.
- **Checked:** WCAG AA for every colour pair (`src/tests/contrast.test.ts` parses
  `tokens.css`); Playwright fails on any browser console error. Some light-theme accents were
  darkened from the original spec to pass AA (e.g. `--signal` #C2410C → #A8380A).

## Verifying the numbers

`backend/scripts/verify_brief.py` re-derives a brief's statistics from its exported files with
its own small standard-library code (it imports nothing from the app): relevant count, pay
disclosure share, predicted salaries excluded, 1.5×IQR outliers, median / p25 / p75, top
employers and per-posting skill counts. It then checks that every number in the summary,
insights and recommendations is among the recomputed values. A test runs it on a fresh run
with zero skips; on the two older samples it reports SKIP for the pay quartiles and skill
counts, because those exports predate `skills.csv` and the annualised-pay column.

## Known limitations

- **Truncated descriptions:** Adzuna returns about 500 characters per posting, so skill
  extraction misses skills listed later in the ad. Skill shares are lower bounds.
- **Demand only:** there is no candidate-supply data. "Hard to fill" is a proxy built from
  demand, competition, pay spread and thin results.
- **Salary period heuristics** can misclassify, for example a high hourly contractor rate read
  as daily. Text cues win over bands, and conflicting cues fall back to bands. Each conversion
  is counted and listed as an assumption.
- **Coverage varies by country** (19 Adzuna markets). Small cities can return few postings,
  which triggers broadening and Low confidence.
- **No currency conversion:** pay is reported in the market's own currency. A different
  requested currency is noted, never converted with an invented rate.
- **LLM canonicalisation** can occasionally mis-merge skills. Merges are limited to strings
  already in the list, and the alias map handles the common cases deterministically.
- **Gemini free tier:** about 20 requests a day per model. One full run uses roughly 10–12, so
  enable billing (or set a fallback model) before relying on it for demos.
- The relevance filter is title-based. Unusual titles can be missed, and the LLM's
  `is_relevant` flag catches only the opposite error (false positives).

## Deployment (no Docker): Render API + Vercel frontend

The backend (FastAPI + LangGraph) runs on **Render**; the React app is a static build on
**Vercel** and calls the Render API directly (including the live SSE stream, so no proxy
timeout can cut a run off). Both are configured from files in this repo.

**1. Backend on Render** (a plain Web Service, no Blueprint needed)
- Render dashboard → **New → Web Service** → connect GitHub → pick this repo.
- Settings:

  | Field | Value |
  |---|---|
  | Language / Runtime | Python 3 |
  | Branch | `main` |
  | Root Directory | _(leave empty: the repo root)_ |
  | Build Command | `pip install -r requirements.txt` |
  | Start Command | `uvicorn api.main:app --app-dir backend --host 0.0.0.0 --port $PORT` |
  | Instance Type | Free |
  | Health Check Path (Advanced) | `/api/health` |

- **Environment** → add these variables:

  | Key | Value |
  |---|---|
  | `PYTHON_VERSION` | `3.12.8` |
  | `LLM_PROVIDER` / `LLM_MODEL` | `gemini` / `gemini-3.5-flash` |
  | `LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` | `gemini` / `gemini-3.5-flash-lite` |
  | `ADZUNA_CACHE` | `1` |
  | `GOOGLE_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | your own values (only in Render, never in the repo) |
  | `CORS_ORIGINS` | leave for step 3 |

- **Create Web Service**, wait for "Live", then open
  `https://<your-service>.onrender.com/api/health`: it should return `"ok": true`.
- (Optional shortcut: [`render.yaml`](render.yaml) holds the same settings as a Blueprint.)

**2. Frontend on Vercel** (config: [`frontend/vercel.json`](frontend/vercel.json))
- Vercel → Add New → Project → import this repo → **Root Directory: `frontend`**.
- Environment variable: `VITE_API_BASE=https://<your-service>.onrender.com` (no trailing slash).
- Deploy. The rewrite in `vercel.json` makes direct links like `/scout/<id>` load the app.

**3. Connect them:** in Render set `CORS_ORIGINS=https://<your-project>.vercel.app` and redeploy.

Notes:
- Locally nothing changes: `VITE_API_BASE` and `CORS_ORIGINS` are empty and the app is same-origin.
- Render's free plan sleeps after ~15 minutes idle, so the first request can take ~1 minute.
  Its disk is ephemeral: checkpoints, briefs and the Adzuna cache are lost on restart, so a run
  paused across a restart cannot resume. Set `SCOUT_STATE_DIR` on a persistent disk to keep them.
- Keep `MAX_TOOL_CALLS_PER_ROUND` low on a public deployment: the free Adzuna key has a small
  daily quota, and every visitor's run spends your Gemini and Adzuna quota.

**Live link:** https://scout-the-hiring-agent.vercel.app (API: https://scout-the-hiring-agent.onrender.com/api/health). On the free Render plan the first request after ~15 idle minutes can take about a minute while it wakes.

## Repository map

```
frontend/                    React + TS + Vite web app ("Scout")
  src/theme/                 tokens.css (light + dark), ThemeProvider, ThemeToggle
  src/api/                   typed client, SSE hook, run reducer
  src/components/            ClarifyCard, PlanEditor, Dossier (brief), ...
  src/pages/                 Home, Run (mission view + dossier)
  src/tests/                 Vitest: theme, components, reducer, contrast
  e2e/                       Playwright: end-to-end
backend/
  api/                       FastAPI: main.py (routes), runs.py (run manager), events.py (SSE adapter)
  pyproject.toml             the `scout` package (installed with pip install -e ./backend)
  src/scout/config.py        every threshold
  src/scout/llm.py           provider factory + validated structured calls
  src/scout/state.py         AgentState + reducers
  src/scout/schemas.py       Pydantic models
  src/scout/prompts.py       every prompt
  src/scout/graph.py         StateGraph assembly + checkpointer
  src/scout/routing.py       pure conditional edges
  src/scout/tools/adzuna.py  @tool, HTTP, retries, throttle, cache
  src/scout/nodes/           intake, plan, fetch, analyze, brief
  src/scout/analysis/        relevance, salary, demand, skills, outlook
  src/scout/validate.py      number-traceability validator
  src/scout/render.py        Markdown / JSON / CSV
  src/scout/memory.py        LangGraph Store helpers
  src/scout/cli.py           command-line interface
  scripts/                   smoke_llm.py, generate_samples.py
  data/skill_aliases.json    hand-written skill alias map
  tests/                     unit, graph, integration and API tests; e2e_server.py for Playwright
samples/                     the two real-API sample runs (brief JSON + Markdown, questions, postings CSV, log)
docs/graph.md                generated graph diagram
docs/screenshots/            the four screens, light and dark
requirements.txt             pinned Python dependencies
.env / .env.example          configuration (root; .env is git-ignored)
```
