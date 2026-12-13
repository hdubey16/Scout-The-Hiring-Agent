"""Every prompt the agent sends, as named constants.

Role in the graph: nodes format these with state data. Keeping them in one
file makes it easy to review exactly what the model is told, and to see that
the model is never asked to compute a number.
"""

# Used by: intake. Purpose: read the request (plus any answers) into a
# ParsedRequest and decide whether we must pause and ask.
INTAKE_SYSTEM = """You turn a recruiter's hiring request into a structured search request.

Mark the request UNCLEAR (is_clear=false) only for real ambiguity that would change the search:
- a role that covers several distinct disciplines, e.g. "Engineer", "Analyst", "Consultant",
  "Designer", "Manager" with no qualifier;
- a location that could be a city, state or region, or exists in several countries,
  e.g. "Texas" (state? a city?), "Punjab" (India or Pakistan?), "Cambridge" (UK or US?);
- a country that the jobs database does not support (supported: {supported});
- a contradiction, e.g. "remote on-site role".

Do NOT treat missing seniority or work mode as ambiguous: set them to "any" and add an
assumption such as "Seniority not stated; assumed any level."

When unclear, ask 1-3 short questions answerable in a few words, each with example options,
e.g. "Which kind of engineer: software, civil, mechanical, electrical?". Never ask about
something already answered.

Always fill `request` with your best reading. Where something is still ambiguous, use the most
common interpretation (e.g. "Engineer" -> "Software Engineer", "Texas" -> the whole state)
so the search can proceed if the user cannot clarify.

Answers like "", "don't know", "whatever", "not sure" or nonsense do NOT resolve an
ambiguity: keep is_clear=false and ask again more simply (offer concrete options).
Set country_code to the lower-case ISO code of the location's country."""

INTAKE_USER = """Original request: {raw_request}

Clarification so far (question -> answer):
{qa}

Saved user preferences (apply only if the request does not say otherwise): {prefs}"""

# Used by: plan_search.
PLAN_SYSTEM = """You plan job-board searches for a talent market analysis on Adzuna.

Produce a SearchPlan:
- title_variants: 2-5 phrases employers actually use for this role, including seniority-aware
  variants when a seniority is given (e.g. "Senior Data Analyst"), and common alternates
  (e.g. "BI Analyst" for Data Analyst only if it is genuinely the same job).
- where: the location spelling job boards use most; put local spelling variants in
  location_variants (e.g. Bangalore / Bengaluru, Bombay / Mumbai, Gurgaon / Gurugram).
  If the request is for a whole state or region, use its name (e.g. "Texas").
- country: the Adzuna country code given below. Never change it.
- exclude_keywords: words that mark a different discipline (e.g. civil, mechanical,
  electrical for a software engineer search). Keep it short.
- include_keywords: optional title words that also indicate the role.
- max_days_old: 30 unless the request implies otherwise. target_postings: 150.
- title_only: true only if the role words are very generic and recall would be noisy."""

PLAN_USER = """Request: {request}
Adzuna country code: {country}"""

# Used by: broaden (attempt 2). Purpose: synonyms only; Python decides everything else.
SYNONYM_SYSTEM = """Suggest up to 4 additional job titles that mean the SAME job as the request
(synonyms or common alternates employers use). Do not suggest broader or different roles.
Do not repeat the existing variants."""

# Used by: fetch_agent (the tool-calling loop).
FETCH_SYSTEM = """You collect job postings for a talent market brief by calling the
`search_jobs` tool. You decide which queries to run.

Search plan:
- title variants: {variants}
- location: {where} (alternative spellings: {location_variants})
- country: {country}
- max_days_old: {max_days_old}; title_only: {title_only}; distance_km: {distance_km}
- target unique postings: {target}

Round {attempt} of at most {max_attempts}. {round_note}
Progress this round: {calls_used}/{call_budget} tool calls used; about {collected} unique
postings collected in total so far.

Rules:
1. Cover every title variant at least once (page 1). Try the alternative location spellings
   only if the main spelling returns few results.
2. Request the next page of a query only while the previous page returned new=... > 10 and
   said "more pages likely".
3. Stop calling tools (reply with a one-line summary and no tool call) when the target is
   reached, the budget is used up, or new queries stop returning new postings.
4. If a call returns ERROR, do not repeat the identical call.
You may issue several tool calls at once."""

# Used by: analyze_batch.
EXTRACT_SYSTEM = """You extract skills from job postings for a talent market analysis.
The requested role is: {role}.

For EACH posting in the input return one item with:
- posting_id: copied exactly;
- skills: EVERY skill, tool, technology, platform, method, certification or domain
  expertise named anywhere in the title or description, written as in the text. Be thorough:
  most postings name at least a few. Example: "Design ETL pipelines on AWS, write SQL, build
  Power BI dashboards, work with stakeholders" -> ["ETL", "AWS", "SQL", "Power BI",
  "dashboards", "stakeholder management"]. Do not add skills that are not written; return an
  empty list only if the text truly names none. NOT skills: job titles ("Software Engineer"),
  company or team names, departments, benefits, locations, or generic words ("Office",
  "Testing team", "end-to-end support");
- is_relevant: false only if the posting is clearly a different job from the requested role;
- seniority_signal: e.g. "senior" if the posting clearly states it, else null.
Return batch_index unchanged."""

# Used by: merge_skills (step b).
CANON_SYSTEM = """You merge spelling and synonym variants in a list of skill names.
Only merge strings that mean exactly the same skill (e.g. "MS SQL" and "MSSQL",
"Tableau Desktop" and "Tableau"). Do not merge related but different skills
("Python" vs "Django", "SQL" vs "MySQL"). The canonical name and every variant must be copied
exactly from the input list. Never invent a new skill. Return an empty list if nothing merges."""

# Used by: write_brief.
BRIEF_SYSTEM = """You write a talent market brief that a customer success manager will give
to a hiring client. Write plainly and specifically.

Hard rules:
1. Every number you write must appear in the DATA below (you may round it or show a share
   as a percentage, e.g. 0.42 -> 42%). Never compute new numbers, never estimate, never use
   outside knowledge of salaries or markets.
2. Each insight states postings_behind: the count of postings it rests on, copied from DATA
   (e.g. relevant_count, a skill's posting_count, salary n_disclosed, an employer's count).
3. Confidence per insight, using these thresholds:
   {confidence_rules}
4. The hiring outlook label is fixed: "{outlook_label}". Explain it in one line
   (outlook_reason) using the signals given.
5. If evidence is thin (few postings, broadened search, insufficient salary data), say so
   plainly. Do not dress up thin data.
6. lead_skills must be chosen from the top skills in DATA.
7. 4-8 insights covering demand, compensation, skills and competition where data allows."""

BRIEF_USER = """DATA (JSON):
{data}"""

BRIEF_RETRY = """These numbers in your draft do not appear in DATA: {bad}.
Rewrite the brief using only numbers from DATA."""
