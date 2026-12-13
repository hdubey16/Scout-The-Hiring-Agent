# Talent Market Scout

A LangGraph agent that turns a hiring request ("Data Analyst, Bangalore") into an
evidence-backed **talent market brief**. It covers how many relevant jobs are open and who is
hiring, what they pay, which skills employers want most, and how hard the role will be to hire.
If the request is ambiguous, it pauses to ask 1–3 questions. It fetches live postings from the
Adzuna API through a tool the model drives, computes every statistic in plain Python, and has an
LLM write the prose under a validator that rejects any number it cannot trace back to the data.

**Example brief:** see [`backend/samples/`](backend/samples/) for two full briefs generated with the real APIs
(each with `brief.md`, `brief.json`, `postings.csv`, `questions.json` and `run_log.txt`).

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

## Architecture

```mermaid
graph TD;
  START([start]) --> intake
  intake -. "unclear and rounds < 2" .-> clarify
  intake -. "clear, or cap reached" .-> plan_search
  clarify -- "interrupt() / Command(resume)" --> intake
  plan_search --> fetch_agent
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

With `PLAN_APPROVAL=1` (or `--approve-plan`), an `approve_plan` pause sits between
`plan_search` and `fetch_agent`. [`docs/graph.md`](docs/graph.md) holds both diagrams,
generated from the compiled graph with `get_graph().draw_mermaid()`.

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
| `assess_outlook` | no | Deterministic Favourable / Competitive / Hard-to-fill rule. |
| `write_brief` | yes | The LLM sees only computed facts. Python validates every number, recomputes confidence, and fills the outlook label, salary band, evidence ids and run notes. |
| `render_markdown` | no | Writes `brief.md`, `brief.json` and `postings.csv` to `backend/outputs/<thread_id>/`. |
| `save_preferences` | no | Writes currency and last location to the Store under `("preferences", user_id)`. |

### State (`backend/src/scout/state.py`)

| Field | Type / reducer | Purpose |
|---|---|---|
| `raw_request` | `str` | The user's original text, never modified |
| `request` | `ParsedRequest` | Structured request; rewritten by every intake pass |
| `ambiguities` | `list[str]` | What intake found unclear in its latest pass |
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

- **Sarvam key:** create an API key in the Sarvam AI dashboard and set `SARVAM_API_KEY`.
- **Adzuna keys (free):** register at <https://developer.adzuna.com>, create an app, and set
  `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
- Check the model works: `python backend/scripts/smoke_llm.py` (plain prompt, tool call, structured output).

## How to run

```bash
python -m scout.cli "Data Analyst, Bangalore"                 # interactive
python -m scout.cli "Engineer, Texas" --non-interactive "Software engineer|Whole state"
python -m scout.cli "Data Analyst, Pune" --approve-plan --user-id alice --currency USD
python -m scout.cli --thread-id <id>                          # resume a paused run after a restart
streamlit run frontend/app.py                                          # web UI
python backend/scripts/generate_samples.py                            # regenerate samples/ (real APIs)
pytest -q && ruff check . && ruff format --check .            # tests and lint
```

Missing or bad keys produce a one-line `Configuration error: ...` and exit code 2, never a
stack trace.

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` / `LLM_MODEL` | `sarvam` / `sarvam-105b` | `sarvam`, `openai`, `anthropic` or `gemini` (the last two need `pip install langchain-anthropic` or `langchain-google-genai`) |
| `SARVAM_CLIENT` | `sarvam_native` | `sarvam_openai` uses Sarvam's OpenAI-compatible endpoint through `ChatOpenAI` |
| `LLM_FALLBACK_PROVIDER` / `LLM_FALLBACK_MODEL` | empty | Fallback model after validation retries or provider errors |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | none | Adzuna credentials |
| `ADZUNA_CACHE` | `1` | Disk cache in `.cache/adzuna/` with a 24h TTL (protects the free-tier limits) |
| `ADZUNA_MIN_INTERVAL` | `1.5` | Seconds between live API calls |
| `ADZUNA_CACHE_ONLY` | `0` | `1` serves only cached responses and never spends a call (demo rehearsal); misses appear as errors |
| `MAX_TOOL_CALLS_PER_ROUND` / `MAX_PAGES_PER_VARIANT` | `12` / `5` | API budget per fetch round and per query. The samples were generated with `4` / `2` for a 25-call/day key |
| `MIN_RELEVANT` | `30` | Relevant postings needed before broadening stops |
| `BATCH_SIZE` | `50` | Postings per skill-extraction batch |
| `PLAN_APPROVAL` | `0` | `1` adds the plan-approval pause |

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
   and keeps Streamlit reruns on the same thread.
4. **Structured output.** Every LLM output goes through `llm.structured_call`:
   `with_structured_output(schema, method="function_calling", include_raw=True)`. With
   `include_raw`, a validation failure comes back as data, not an exception, so the helper can
   feed the error back to the model (2 retries), then try the fallback model, then return
   `None` so the node degrades gracefully. Free text is never regex-parsed into structure. The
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

- **A third dedupe key.** In a real Texas run, one employer posted an identical ad in 12
  cities, which inflated skill and salary counts (64 "postings" were 43 distinct ads). Same
  company + title + opening text now counts once. Demand counts are therefore conservative:
  one ad listed in 12 cities counts as one opening.
- **Lessons from live Sarvam runs** (each has a regression test): the model leaves out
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
- The Streamlit expander shows the Mermaid source. Streamlit has no native Mermaid renderer,
  and fetching a PNG would need a network call to mermaid.ink.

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
- The relevance filter is title-based. Unusual titles can be missed, and the LLM's
  `is_relevant` flag catches only the opposite error (false positives).

## Deployment (Streamlit Community Cloud)

1. Push the repo to GitHub (`.env`, `backend/.scout/`, `backend/.cache/` and `backend/outputs/` are git-ignored).
2. In Streamlit Cloud, choose **New app**, point it at `frontend/app.py`, and pick Python 3.12.
3. Under **Settings → Secrets**, add the same keys as `.env` (TOML format, e.g.
   `SARVAM_API_KEY = "..."`). `frontend/app.py` copies `st.secrets` into the environment before
   importing the agent.
4. Cloud storage is ephemeral: the SQLite checkpoint and cache survive reruns within a session
   container, but not redeploys.

## Repository map

```
frontend/
  app.py                     Streamlit UI (imports the agent package directly)
backend/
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
  samples/                   the two real-API sample briefs
  tests/                     unit, graph, integration and Streamlit tests
docs/graph.md                generated graph diagrams
requirements.txt             pinned dependencies (root, for Streamlit Cloud)
.env / .env.example          configuration (root; .env is git-ignored)
```
