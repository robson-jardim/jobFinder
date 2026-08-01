from __future__ import annotations

from dataclasses import asdict, dataclass, field
from dataclasses import fields as dataclass_fields
from datetime import date, datetime
from typing import Any


@dataclass
class Company:
    name: str
    ticker: str = ""
    headquarters: str = ""
    us_headquartered: bool = False
    industry: str = "Not confirmed"
    mission: str = "Not confirmed"
    etfs: list[str] = field(default_factory=list)
    growth_drivers: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    recent_performance: str = "Not researched"
    recent_news: list[str] = field(default_factory=list)
    five_year_outlook: str = "Analysis unavailable"
    career_assessment: str = "Not researched"
    sponsorship_assessment: str = "Unknown"
    great_place_rating: str = "Not rated"
    everify: str = "unknown"
    sponsorship_history: str = "unknown"
    sources: list[str] = field(default_factory=list)


@dataclass
class Salary:
    minimum: float | None = None
    maximum: float | None = None
    currency: str = "USD"
    period: str = "year"
    employer_published: bool = False
    source: str = ""
    method: str = ""
    confidence: str = "Low"

    @property
    def display(self) -> str:
        if self.minimum is None and self.maximum is None:
            return "Not published"
        prefix = "" if self.employer_published else "Estimated "
        lo = f"${self.minimum:,.0f}" if self.minimum is not None else "?"
        hi = f"${self.maximum:,.0f}" if self.maximum is not None else "?"
        return f"{prefix}{lo}–{hi}/{self.period}"


@dataclass
class Job:
    unique_id: str
    company: str
    title: str
    location: str
    url: str
    source: str
    requisition_id: str = ""
    city: str = ""
    state: str = ""
    category: str = "Electronic Engineering"
    employment_type: str = "Not confirmed"
    arrangement: str = "onsite"
    publication_date: date | None = None
    publication_date_confirmed: bool = False
    first_detected: date | None = None
    last_verified: date | None = None
    deadline: date | None = None
    description: str = ""
    description_summary: str = ""
    required_qualifications: list[str] = field(default_factory=list)
    preferred_qualifications: list[str] = field(default_factory=list)
    salary: Salary = field(default_factory=Salary)
    etfs: list[str] = field(default_factory=list)
    sponsorship: str = "Unknown"
    sponsorship_notes: list[str] = field(default_factory=list)
    everify: str = "Unknown"
    restrictions: list[str] = field(default_factory=list)
    score: float = 0
    score_breakdown: dict[str, float] = field(default_factory=dict)
    score_penalties: dict[str, float] = field(default_factory=dict)
    ranking_reasons: list[str] = field(default_factory=list)
    cautions: list[str] = field(default_factory=list)
    disqualified: bool = False
    is_repost: bool = False
    duplicates_collapsed: int = 0
    resume_keywords: list[str] = field(default_factory=list)
    skills_to_emphasize: list[str] = field(default_factory=list)
    resume_evidence: list[str] = field(default_factory=list)
    suggested_bullet: str = ""
    resume_gaps: list[str] = field(default_factory=list)
    interview_topics: list[str] = field(default_factory=list)
    content_hash: str = ""
    active: bool = True
    is_new: bool = True
    change_status: str = "new"
    sources: list[str] = field(default_factory=list)

    DATE_FIELDS = ("publication_date", "first_detected", "last_verified", "deadline")

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        for key in self.DATE_FIELDS:
            if value[key]:
                value[key] = value[key].isoformat()
        value["salary"]["display"] = self.salary.display
        return value

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Job":
        """Rebuild a Job from a stored snapshot, so a report can be re-rendered."""
        fields = {item.name for item in dataclass_fields(cls)}
        data = {key: item for key, item in value.items() if key in fields}
        for key in cls.DATE_FIELDS:
            if data.get(key):
                data[key] = date.fromisoformat(data[key])
        salary = dict(data.get("salary") or {})
        salary.pop("display", None)
        data["salary"] = Salary(**salary)
        return cls(**data)


@dataclass
class RunStats:
    generated_at: datetime
    companies_searched: int = 0
    jobs_reviewed: int = 0
    qualifying_jobs: int = 0
    newly_identified: int = 0
    removed_jobs: int = 0
    etf_holdings: int = 0
    duplicates_collapsed: int = 0
    source_errors: list[str] = field(default_factory=list)
