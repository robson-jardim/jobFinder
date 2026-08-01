from __future__ import annotations

import re
from statistics import median

from job_finder.models import Job, Salary
from job_finder.normalization import normalized

# Minimum comparable postings before an estimate is worth showing at all.
MINIMUM_SAMPLE = 2
MEDIUM_CONFIDENCE_SAMPLE = 5

ROLE_FAMILIES = (
    "electronics", "electrical", "hardware", "embedded", "firmware", "test",
    "validation", "verification", "controls", "automation", "power", "rf",
    "semiconductor", "manufacturing", "reliability", "systems", "robotics",
    "mechatronics", "product", "quality", "design",
)


def role_family(title: str) -> str:
    """A coarse bucket so comparable postings can be grouped without a model."""
    tokens = set(normalized(title).split())
    for family in ROLE_FAMILIES:
        if family in tokens:
            return family
    return "engineering"


def observation(job: Job) -> dict | None:
    """A comparable data point, only ever from an employer-published range."""
    if not job.salary.employer_published or job.salary.minimum is None:
        return None
    return {
        "family": role_family(job.title),
        "state": job.state,
        "period": job.salary.period,
        "minimum": job.salary.minimum,
        "maximum": job.salary.maximum if job.salary.maximum is not None else job.salary.minimum,
    }


def estimate_salary(job: Job, history_salaries: list[dict] | None = None) -> Job:
    """Attach an estimated range when the employer published none.

    The estimate is the median of employer-published ranges already collected for
    the same role family, preferring the same state. It is always labelled as an
    estimate with its method and sample size, and no estimate is produced when
    there is nothing to base one on. Nothing here invents a number.
    """
    if job.salary.employer_published or not history_salaries:
        return job

    family = role_family(job.title)
    same_state = [
        row for row in history_salaries
        if row["family"] == family and row["state"] == job.state and job.state
    ]
    same_family = [row for row in history_salaries if row["family"] == family]
    sample, basis = (
        (same_state, f"{job.state} postings for comparable {family} roles")
        if len(same_state) >= MINIMUM_SAMPLE
        else (same_family, f"postings for comparable {family} roles in all included states")
    )
    if len(sample) < MINIMUM_SAMPLE:
        return job

    periods = {row["period"] for row in sample}
    period = sample[0]["period"] if len(periods) == 1 else "year"
    job.salary = Salary(
        minimum=round(median(row["minimum"] for row in sample), -2),
        maximum=round(median(row["maximum"] for row in sample), -2),
        period=period,
        employer_published=False,
        source="Employer-published ranges previously collected by this tool",
        method=(
            f"Median of {len(sample)} employer-published ranges from {basis}. "
            "This is an estimate, not employer-published compensation."
        ),
        confidence="Medium" if len(sample) >= MEDIUM_CONFIDENCE_SAMPLE else "Low",
    )
    return job


# Plausibility bounds. A parsed range outside these is a misread, not a salary,
# and the brief forbids presenting a wrong number as employer-published pay.
PLAUSIBLE = {"year": (10_000, 1_000_000), "hour": (7, 500), "month": (1_000, 100_000)}

RANGE = re.compile(
    r"\$\s*([0-9]{1,3}(?:,\d{3})*(?:\.\d+)?)\s*([kK])?"
    r"\s*(?:-|–|—|to)\s*"
    r"\$?\s*([0-9]{1,3}(?:,\d{3})*(?:\.\d+)?)\s*([kK])?"
    r"(?:\s*(?:per|/|a)\s*(year|hour|hr|annum|month|yr))?",
    re.I,
)


def parse_published_range(text: str) -> Salary | None:
    """Extract a range the employer states in the description, or None.

    Handles the "$110-135K" shorthand, where a single K applies to both ends,
    and rejects anything implausible rather than publishing a misparse.
    """
    match = RANGE.search(text or "")
    if not match:
        return None
    low = float(match.group(1).replace(",", ""))
    high = float(match.group(3).replace(",", ""))
    if match.group(2) or match.group(4):  # "$110-135K" means both ends are thousands
        low *= 1000
        high *= 1000
    if high < low:
        return None
    period = (match.group(5) or "year").lower()
    period = {"hr": "hour", "annum": "year", "yr": "year"}.get(period, period)
    floor, ceiling = PLAUSIBLE.get(period, PLAUSIBLE["year"])
    if not (floor <= low <= ceiling and floor <= high <= ceiling):
        return None
    return Salary(
        minimum=low,
        maximum=high,
        period=period,
        employer_published=True,
        method="Range extracted from the employer job description",
        confidence="High",
    )
