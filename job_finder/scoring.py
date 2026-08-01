from __future__ import annotations

from datetime import date

from job_finder.analysis import matched_skills
from job_finder.eligibility import mandatory_experience_years, role_matches
from job_finder.models import Company, Job

# The spec's weighted model. The keys are the report's category labels and the
# values are the maximum points each category can contribute; they total 100.
WEIGHTS = {
    "Role relevance": 20,
    "Entry-level suitability": 15,
    "Geographic preference": 15,
    "Work authorization and sponsorship": 15,
    "Company growth and outlook": 10,
    "Learning and career development": 10,
    "Compensation quality": 5,
    "Job freshness": 5,
    "Industry and strategy alignment": 5,
}

SPONSORSHIP_POINTS = {
    "High sponsorship potential": 15,
    "Moderate sponsorship potential": 12,
    "Unknown": 8,
    "Low sponsorship potential": 5,
    "Sponsorship unlikely": 1,
}

SOFTWARE_ONLY_TITLES = (
    "software engineer", "web developer", "frontend", "front end", "back end",
    "backend", "full stack", "data scientist", "data engineer", "mobile engineer",
)

ENGINEERING_SECTORS = (
    "semiconductor", "electronic", "electrical", "instrument", "aerospace",
    "aircraft", "motor", "energy", "petroleum", "power", "machinery",
    "industrial", "communications", "computer", "measuring", "battery",
    "transportation", "manufactur",
)


def role_relevance(job: Job, config: dict) -> float:
    """Graded relevance rather than a keyword yes/no.

    Title alignment carries most of the weight; hands-on electronics evidence in
    the description carries the rest. A posting whose title is pure software and
    whose text shows no hardware work is capped low instead of scoring as a match.
    """
    title = job.title.lower()
    skills = matched_skills(job)
    points = 12.0 if role_matches(job, config.get("search_keywords", [])) else 4.0
    points += min(8.0, 2.0 * len(skills))
    software_only = any(term in title for term in SOFTWARE_ONLY_TITLES)
    if software_only and not any(
        signal in skills for signal in ("PCB design", "FPGA/Verilog", "analog and digital electronics",
                                        "power electronics", "RF", "oscilloscopes and lab equipment")
    ):
        points = min(points, 8.0)
    return round(min(points, WEIGHTS["Role relevance"]), 1)


def entry_level_fit(job: Job, config: dict) -> float:
    body = f"{job.title} {job.description}".lower()
    if any(term in body for term in config.get("entry_level_terms", [])):
        return 15.0
    years = mandatory_experience_years(body)
    if years is None:
        return 11.0
    return 13.0 if years <= 2 else 5.0


def geographic_fit(job: Job, config: dict) -> float:
    if job.state in config.get("preferred_states", []):
        return 15.0
    if job.state in config.get("secondary_states", []):
        return 11.0
    if job.state in config.get("exception_states", []):
        return 9.0
    if job.arrangement in ("remote", "hybrid"):
        return 8.0
    if job.state in config.get("excluded_states", []):
        return 0.0
    return 5.0


def company_outlook(company: Company) -> float:
    evidence = sum(
        [
            bool(company.growth_drivers),
            company.recent_performance not in ("", "Not researched"),
            bool(company.risks),
            bool(company.sources),
        ]
    )
    return {0: 5.0, 1: 6.5, 2: 8.0, 3: 9.0}.get(evidence, 10.0)


def learning_potential(company: Company, job: Job) -> float:
    text = f"{company.career_assessment} {job.description}".lower()
    if company.career_assessment in ("", "Not researched", "Insufficient verified evidence to rate."):
        base = 5.0
    else:
        base = 8.0
    if any(term in text for term in ("rotational", "mentorship", "mentoring", "development program",
                                     "training program", "new graduate program")):
        base += 2.0
    return min(base, WEIGHTS["Learning and career development"])


def compensation_quality(job: Job) -> float:
    if job.salary.employer_published:
        return 5.0
    if job.salary.minimum is not None or job.salary.maximum is not None:
        return 3.0
    return 1.0


def freshness(job: Job, config: dict, today: date) -> float:
    if not job.publication_date:
        return 0.0
    window = max(1, int(config["maximum_job_age_days"]))
    age = max(0, (today - job.publication_date).days)
    return round(max(0.0, 5.0 * (1 - age / window)), 1)


def strategy_alignment(company: Company) -> float:
    industry = company.industry.lower()
    if industry in ("", "not confirmed"):
        return 1.0
    return 5.0 if any(sector in industry for sector in ENGINEERING_SECTORS) else 3.0


def penalties(job: Job, company: Company, config: dict) -> dict[str, float]:
    """The spec's penalty list, recorded individually so the report can show them."""
    found: dict[str, float] = {}
    body = f"{job.title} {job.description}"
    years = mandatory_experience_years(body)
    if years is not None and years > 2:
        found[f"Requires {years} years of experience"] = -12.0
    if job.publication_date is None or not job.publication_date_confirmed:
        found["Publication date could not be confirmed"] = -10.0
    if job.sponsorship == "Sponsorship unlikely":
        found["Employer states no current or future sponsorship"] = -12.0
    if any("export-control" in item.lower() or "export control" in item.lower() for item in job.restrictions):
        found["Export-control eligibility limits"] = -8.0
    if job.everify.lower() not in ("yes", "true", "participant", "enrolled"):
        found["E-Verify participation is unconfirmed (matters for STEM OPT)"] = -3.0
    if any(term in " ".join(job.restrictions).lower() for term in ("citizenship", "clearance")):
        found["Citizenship or security-clearance requirement"] = -15.0
    if not role_matches(job, config.get("search_keywords", [])):
        found["Weak electronics or electrical engineering alignment"] = -10.0
    if not job.salary.employer_published:
        found["Salary is not employer published"] = -2.0
    if job.state in config.get("excluded_states", []):
        found["West Coast or western-state location"] = -20.0
    if job.is_repost:
        found["Appears to be a repost of an earlier requisition"] = -6.0
    return found


def score_job(job: Job, company: Company, config: dict, today: date) -> Job:
    breakdown = {
        "Role relevance": role_relevance(job, config),
        "Entry-level suitability": entry_level_fit(job, config),
        "Geographic preference": geographic_fit(job, config),
        "Work authorization and sponsorship": float(SPONSORSHIP_POINTS.get(job.sponsorship, 0)),
        "Company growth and outlook": company_outlook(company),
        "Learning and career development": learning_potential(company, job),
        "Compensation quality": compensation_quality(job),
        "Job freshness": freshness(job, config, today),
        "Industry and strategy alignment": strategy_alignment(company),
    }
    applied = penalties(job, company, config)
    job.score_breakdown = breakdown
    job.score_penalties = applied
    job.score = round(max(0.0, min(100.0, sum(breakdown.values()) + sum(applied.values()))), 1)

    ranked = sorted(breakdown.items(), key=lambda item: item[1] / WEIGHTS[item[0]], reverse=True)
    job.ranking_reasons = [
        f"{value}/{WEIGHTS[name]} {name.lower()}" for name, value in ranked[:3]
    ] + [f"{value} {name.lower()}" for name, value in sorted(applied.items(), key=lambda i: i[1])[:2]]
    return job
