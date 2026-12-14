"""All Pydantic models: LLM output contracts, domain records and the final brief.

Role in the graph: these classes are the contracts between nodes. Field
descriptions are written as *instructions* because LangChain sends them to the
model as the tool/JSON schema when we call ``with_structured_output``.

Two families:
* LLM-facing models (``IntakeResult``, ``SearchPlan``, ``BatchSkills``,
  ``SkillMerges``, ``BriefDraft``): what the model is allowed to produce.
* Python-computed models (``Posting``, ``MarketStats``, ``OutlookSignals``,
  ``MarketBrief``...): numbers that only Python fills in.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Seniority = Literal["intern", "junior", "mid", "senior", "lead", "any"]
WorkMode = Literal["remote", "hybrid", "on-site", "any"]
Confidence = Literal["High", "Medium", "Low"]
InsightCategory = Literal["demand", "compensation", "skills", "competition"]
OutlookLabel = Literal["Favourable", "Competitive", "Hard to fill"]


# --------------------------------------------------------------------------- intake
class ParsedRequest(BaseModel):
    """The hiring request in structured form."""

    role: str = Field(
        description="Job role as the user means it, e.g. 'Data Analyst'. If ambiguous, put the "
        "most common interpretation here (e.g. 'Engineer' -> 'Software Engineer')."
    )
    location: str = Field(
        description="Location as a searchable place name, e.g. 'Bangalore' or 'Texas'."
    )
    country_code: str | None = Field(
        description="REQUIRED. ISO 3166-1 alpha-2 code in lower case for the location's "
        "country, e.g. 'in', 'us', 'gb'. Null if you genuinely cannot tell.",
    )
    location_scope: Literal["city", "region", "country", "unknown"] = Field(
        description="REQUIRED. Whether the location is a city, a region/state, or a whole country.",
    )
    seniority: Seniority = Field(
        default="any", description="Seniority level if stated; otherwise 'any'."
    )
    work_mode: WorkMode = Field(default="any", description="Work mode if stated; else 'any'.")
    currency: str | None = Field(
        default=None,
        description="ISO currency code ONLY if the user explicitly asked for one, else null.",
    )
    notes: str | None = Field(
        default=None, description="Any other constraint the user stated, in a few words."
    )

    @field_validator("country_code", "currency", "notes", mode="before")
    @classmethod
    def _null_strings(cls, v):
        """Real runs: the model sent the string "NULL" instead of JSON null."""
        if isinstance(v, str) and v.strip().lower() in {"", "null", "none", "n/a"}:
            return None
        return v

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str | None) -> str | None:
        """ISO codes are upper case ("usd" from a model or a user -> "USD")."""
        return v.strip().upper() if isinstance(v, str) else v


class IntakeResult(BaseModel):
    """Result of reading the request (and any clarification answers so far)."""

    request: ParsedRequest = Field(description="Best structured reading of the request.")
    is_clear: bool = Field(
        description="True if the request can be searched as-is. Missing seniority or work "
        "mode does NOT make a request unclear."
    )
    ambiguities: list[str] = Field(
        default_factory=list,
        description="Each unresolved ambiguity with a short reason, e.g. \"'Engineer' spans "
        'software, civil, mechanical and electrical"',
    )
    questions: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="0-3 targeted questions, answerable in a few words, with example options, "
        "e.g. 'Which kind of engineer: software, civil, mechanical, electrical?'. Empty if clear.",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        description="Defaults you applied, e.g. 'Seniority not stated; assumed any level.'",
    )


class QA(BaseModel):
    """One clarification question and the user's answer."""

    question: str
    answer: str
    round: int


# --------------------------------------------------------------------------- plan
class SearchPlan(BaseModel):
    """How the fetch agent should search Adzuna."""

    title_variants: list[str] = Field(
        min_length=1,
        max_length=8,
        description="2-5 job-title search phrases covering common naming and seniority, e.g. "
        "['Data Analyst', 'Business Data Analyst', 'Senior Data Analyst'].",
    )
    where: str = Field(
        description="Location to search. Prefer the spelling job boards use most "
        "(e.g. 'Bangalore'); list alternative spellings in location_variants."
    )
    location_variants: list[str] = Field(
        default_factory=list,
        description="Local spelling variants of the location, e.g. ['Bengaluru'].",
    )
    country: str = Field(description="Adzuna country code in lower case, e.g. 'in'.")
    max_days_old: int = Field(default=30, ge=1, le=365, description="Recency window in days.")
    target_postings: int = Field(
        default=150, ge=10, le=600, description="Unique postings to aim for."
    )
    include_keywords: list[str] = Field(
        default_factory=list,
        description="Words that, if in a title, make the posting relevant even without a "
        "title-variant match, e.g. ['analytics'].",
    )
    exclude_keywords: list[str] = Field(
        default_factory=list,
        description="Words that make a posting irrelevant, e.g. ['civil', 'mechanical'] for a "
        "software engineer search.",
    )
    title_only: bool = Field(
        default=False, description="True to match the search phrase against titles only."
    )
    distance_km: int | None = Field(
        default=None, description="Search radius in km around 'where'; null for default."
    )
    rationale: str = Field(description="One or two sentences on why this plan fits the request.")


# --------------------------------------------------------------------------- postings
class Posting(BaseModel):
    """One normalised Adzuna posting. Built in Python, never by the LLM."""

    id: str
    title: str
    company: str = "Unknown"
    location: str = ""
    area: list[str] = Field(default_factory=list)
    created: datetime | None = None
    description: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_is_predicted: bool = False
    contract_time: str | None = None
    contract_type: str | None = None
    url: str = ""
    category: str | None = None
    source_query: str = ""
    relevant: bool = True
    relevance_reason: str = ""


# --------------------------------------------------------------------------- skills
class PostingSkills(BaseModel):
    """Skills extracted from one posting."""

    posting_id: str = Field(description="The exact id of the posting, copied from the input.")
    skills: list[str] = Field(
        description="REQUIRED. Skills, tools and technologies as written in the posting "
        "(e.g. 'SQL', 'Power BI', 'stakeholder management'). Only skills actually mentioned. "
        "No duplicates.",
    )
    is_relevant: bool = Field(
        default=True,
        description="False if the posting is clearly not the requested role (e.g. a civil "
        "engineer posting in a software engineer search).",
    )
    seniority_signal: str | None = Field(
        default=None, description="Seniority implied by the posting, if obvious (e.g. 'senior')."
    )


class BatchSkills(BaseModel):
    """Skill extraction result for one batch of postings."""

    batch_index: int = Field(description="Copy the batch index given in the input.")
    items: list[PostingSkills] = Field(description="Exactly one item per posting in the batch.")


class SkillMerge(BaseModel):
    """One proposed merge of variant spellings into a canonical skill."""

    canonical: str = Field(description="One of the input strings to keep as the canonical name.")
    variants: list[str] = Field(
        description="Other input strings that mean exactly the same skill. Only strings from "
        "the input list."
    )


class SkillMerges(BaseModel):
    """LLM-proposed merges; validated in Python before use."""

    merges: list[SkillMerge] = Field(
        default_factory=list,
        description="Only merge true spelling/synonym variants. Do not invent skills. Do not "
        "merge related-but-different skills (e.g. 'Python' and 'Django').",
    )


class SkillCount(BaseModel):
    skill: str
    posting_count: int
    share: float = Field(ge=0, le=1)
    variants_merged: list[str] = Field(default_factory=list)


# --------------------------------------------------------------------------- stats
class SalaryStats(BaseModel):
    currency: str
    period: Literal["annual"] = "annual"
    n_disclosed: int = 0
    n_predicted_excluded: int = 0
    n_outliers_dropped: int = 0
    disclosure_share: float = 0.0
    sufficient: bool = False
    median: float | None = None
    p25: float | None = None
    p75: float | None = None
    min: float | None = None
    max: float | None = None
    n_period_converted: int = 0
    source_currency: str | None = Field(
        default=None, description="Postings' currency when figures were converted, else null."
    )
    fx_rate: float | None = Field(
        default=None, description="Multiplier applied: 1 source_currency = fx_rate currency."
    )
    notes: list[str] = Field(default_factory=list)
    values: list[float] = Field(
        default_factory=list, description="Annualised employer salaries used (for charts)."
    )

    @property
    def spread(self) -> float | None:
        """(p75 - p25) / median: a unit-free dispersion measure."""
        if self.median and self.p25 is not None and self.p75 is not None:
            return (self.p75 - self.p25) / self.median
        return None


class Recency(BaseModel):
    share_7d: float = 0.0
    share_14d: float = 0.0
    share_30d: float = 0.0
    newest: datetime | None = None
    oldest: datetime | None = None


class EmployerCount(BaseModel):
    name: str
    count: int


class MarketStats(BaseModel):
    total_fetched: int = 0
    total_unique: int = 0
    relevant_count: int = 0
    adzuna_total_count: int | None = None
    recency: Recency = Field(default_factory=Recency)
    top_employers: list[EmployerCount] = Field(default_factory=list)
    distinct_employers: int = 0
    top_employer_share: float = 0.0
    salary: SalaryStats | None = None
    work_mode_split: dict[str, int] = Field(default_factory=dict)
    contract_time_split: dict[str, int] = Field(default_factory=dict)


class OutlookSignals(BaseModel):
    relevant_count: int
    recent_14d_share: float
    distinct_employers: int
    top_employer_share: float
    pay_spread: float | None
    disclosure_share: float
    broadening_required: bool
    location_broadened: bool
    specialised: bool
    demand: Literal["high", "medium", "low"]
    competition: Literal["high", "low"]
    pay_pressure: Literal["high", "low", "unknown"]
    rules_fired: list[str] = Field(default_factory=list)
    label: OutlookLabel
    reason: str


# --------------------------------------------------------------------------- brief
class InsightDraft(BaseModel):
    """An insight as written by the LLM (validated afterwards)."""

    text: str = Field(
        description="One specific, client-ready sentence. Every number must come from the data."
    )
    category: InsightCategory
    confidence: Confidence = Field(description="Apply the confidence thresholds given.")
    postings_behind: int = Field(
        ge=0, description="How many postings this insight rests on (a count from the data)."
    )
    confidence_reason: str = Field(description="Short reason for the confidence level.")


class RecommendationsDraft(BaseModel):
    job_title: str = Field(description="Suggested job title for the client's ad.")
    lead_skills: list[str] = Field(
        default_factory=list,
        max_length=6,
        description="3-6 skills to lead the job description with, chosen ONLY from the skills "
        "list provided.",
    )
    jd_tips: list[str] = Field(
        default_factory=list, max_length=3, description="Up to 3 short job-description tips."
    )


class BriefDraft(BaseModel):
    """What the LLM writes. Numbers, salary band and run notes are added in Python."""

    summary: str = Field(description="2-3 sentences for a client. Numbers only from the data.")
    insights: list[InsightDraft] = Field(
        max_length=8, description="4-8 insights where the data supports them; fewer if thin."
    )
    recommendations: RecommendationsDraft
    outlook_reason: str = Field(
        description="One line explaining the given hiring outlook label using the signals."
    )


class Insight(BaseModel):
    text: str
    category: InsightCategory
    confidence: Confidence
    postings_behind: int
    confidence_reason: str
    evidence_posting_ids: list[str] = Field(default_factory=list, max_length=5)


class SalaryBand(BaseModel):
    low: float | None = None
    high: float | None = None
    currency: str
    period: str = "annual"
    basis: str


class Recommendations(BaseModel):
    job_title: str
    salary_band: SalaryBand | None = None
    lead_skills: list[str] = Field(default_factory=list, max_length=6)
    jd_tips: list[str] = Field(default_factory=list, max_length=3)
    next_steps: list[str] = Field(default_factory=list)


class HiringOutlook(BaseModel):
    label: OutlookLabel
    reason: str


class RunNotes(BaseModel):
    questions_and_answers: list[QA] = Field(default_factory=list)
    postings_fetched: int = 0
    postings_unique: int = 0
    postings_relevant: int = 0
    postings_analysed: int = 0
    batches_run: int = 0
    fetch_attempts: int = 0
    broadening_steps: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    model_used: str = ""
    data_source: str = "Adzuna API"
    generated_at: datetime


class MarketBrief(BaseModel):
    request: ParsedRequest
    summary: str
    insights: list[Insight] = Field(default_factory=list, max_length=8)
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    stats: MarketStats
    top_skills: list[SkillCount] = Field(default_factory=list)
    run_notes: RunNotes
