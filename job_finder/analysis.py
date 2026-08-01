from __future__ import annotations

import re

from job_finder.models import Company, Job
from job_finder.research.salary import parse_published_range

# Needles must be specific enough that a software posting does not match them.
# Bare "test", "debug", "controls" and "automation" appear in almost every
# engineering description and previously let SRE and security roles through.
SKILLS = {
    "embedded c": ["embedded", "firmware", "microcontroller", "rtos", "bare metal"],
    "C/C++": ["c++", "firmware", "embedded"],
    "Python": ["python"],
    "MATLAB/Simulink": ["matlab", "simulink"],
    "FPGA/Verilog": ["fpga", "verilog", "vhdl", "rtl"],
    "PCB design": ["pcb", "altium", "orcad", "cadence", "schematic capture", "board layout"],
    "analog and digital electronics": ["analog", "digital circuit", "electronics", "mixed-signal",
                                       "mixed signal", "semiconductor"],
    "oscilloscopes and lab equipment": ["oscilloscope", "logic analyzer", "multimeter",
                                        "lab equipment", "spectrum analyzer", "bench test"],
    "hardware debugging": ["hardware debug", "board bring", "bring-up", "bringup", "jtag",
                           "failure analysis", "boundary scan", "in-circuit", "hardware validation"],
    "control systems": ["control system", "plc", "scada", "servo", "motion control",
                        "pid control", "feedback control", "instrumentation"],
    "power electronics": ["power electronics", "inverter", "converter", "power supply", "motor drive"],
    "RF": [" rf ", "radio frequency", "antenna", "microwave", "s-parameter"],
    "Git/Linux": ["git", "linux"],
    "manufacturing processes": ["manufacturing", "yield", "process engineer", "smt", "fabrication"],
}


def classify_sponsorship(job: Job, company: Company) -> None:
    text = job.description.lower()
    no_future = re.search(r"(?:no|not).{0,20}(?:current or future|future).{0,30}sponsor", text)
    no_sponsor = re.search(r"(?:unable|will not|does not).{0,20}sponsor", text)
    citizen = re.search(r"u\.?s\.? citizen(?:ship)?.{0,20}required", text)
    export = re.search(r"\b(?:itar|export control|u\.s\. person)\b", text)
    if citizen:
        job.sponsorship = "Ineligible because of citizenship, clearance, or export-control requirements"
        job.restrictions.append("Explicit U.S. citizenship requirement")
        job.disqualified = True
    elif export:
        job.sponsorship = "Low sponsorship potential"
        job.restrictions.append("Export-control eligibility requires individual confirmation")
    elif no_future:
        job.sponsorship = "Sponsorship unlikely"
        job.cautions.append("Employer states no current or future sponsorship")
    elif no_sponsor:
        job.sponsorship = "Low sponsorship potential"
        job.cautions.append("Job states sponsorship is unavailable")
    elif company.sponsorship_history.lower() in {"high", "established", "yes"}:
        job.sponsorship = "High sponsorship potential"
    elif company.sponsorship_history.lower() in {"moderate", "some"}:
        job.sponsorship = "Moderate sponsorship potential"
    else:
        job.sponsorship = "Unknown"
    job.everify = company.everify.title()
    job.sponsorship_notes.append(
        "Classification is an evidence-based screening estimate, not a sponsorship guarantee."
    )


# Signals that a role genuinely involves electronics, hardware, embedded work,
# controls, or power. "Python", "Git/Linux" and generic "test" are excluded on
# purpose: every cloud and IT posting matches those, which is how a games
# company's "Cloud Systems Engineer" would otherwise read as an EE role.
CORE_ELECTRONICS = frozenset({
    "embedded c",
    "C/C++",
    "FPGA/Verilog",
    "PCB design",
    "analog and digital electronics",
    "oscilloscopes and lab equipment",
    "power electronics",
    "RF",
    "control systems",
    "manufacturing processes",
    "MATLAB/Simulink",
})


def matched_skills(job: Job) -> list[str]:
    """Engineering competencies the posting itself evidences."""
    text = f" {job.title} {job.description} ".lower()
    return [label for label, needles in SKILLS.items() if any(needle in text for needle in needles)]


def electronics_signals(job: Job) -> list[str]:
    """The subset of matched skills that evidence real electronics content."""
    return [skill for skill in matched_skills(job) if skill in CORE_ELECTRONICS]


def tailor_resume(job: Job) -> None:
    matches = matched_skills(job)
    if not matches:
        matches = ["electronic systems", "testing and validation", "root-cause analysis"]
    job.skills_to_emphasize = matches[:10]
    job.resume_keywords = matches[:]
    generic = ["cross-functional collaboration", "technical documentation", "design verification"]
    job.resume_keywords = (job.resume_keywords + generic)[:15]
    job.resume_evidence = [
        f"A project or lab example applying {matches[0]} with a measurable result",
        "A troubleshooting example that identifies the failure, test method, and corrective action",
        "Evidence of collaboration across hardware, software, manufacturing, or test teams",
    ]
    job.suggested_bullet = (
        f"Designed and tested a [system or prototype] using {matches[0]}, "
        "improving [verified metric] by [X%] while collaborating with a [N]-person team."
    )
    job.resume_gaps = [
        f"Confirm hands-on depth with {skill}" for skill in matches[:2]
    ]
    job.interview_topics = [
        f"Design and debugging fundamentals involving {matches[0]}",
        "A structured root-cause analysis from an academic, lab, or internship project",
        "Why this company and how the role supports its engineering priorities",
    ]


def extract_job_facts(job: Job) -> None:
    """Extract only directly published facts; never create a market estimate here."""
    text = job.description
    published = parse_published_range(text)
    if published:
        published.source = job.url
        job.salary = published
    sentences = [part.strip(" •-\t") for part in re.split(r"[\n\r]+|(?<=[.;])\s+", text) if part.strip()]
    job.required_qualifications = [
        item for item in sentences
        if re.search(r"\b(required|must have|minimum qualification|bachelor)", item, re.I)
    ][:8]
    job.preferred_qualifications = [
        item for item in sentences if re.search(r"\b(preferred|nice to have|plus)\b", item, re.I)
    ][:8]


def fallback_company_profile(source: dict) -> Company:
    return Company(
        name=source["company"],
        ticker=source.get("ticker", ""),
        headquarters=source.get("headquarters", "Not confirmed"),
        us_headquartered=bool(source.get("us_headquartered", False)),
        industry=source.get("industry", "Not confirmed"),
        mission=source.get("mission", "Not confirmed"),
        etfs=list(source.get("etfs", [])),
        growth_drivers=list(source.get("growth_drivers", [])),
        risks=list(source.get("risks", [])),
        recent_performance=source.get("recent_performance", "Not researched"),
        recent_news=list(source.get("recent_news", [])),
        five_year_outlook=source.get("five_year_outlook", "Analysis unavailable; verify current filings."),
        career_assessment=source.get("career_assessment", "Insufficient verified evidence to rate."),
        sponsorship_assessment=source.get("sponsorship_history", "Unknown"),
        great_place_rating=source.get("great_place_rating", "Not rated"),
        everify=source.get("everify", "unknown"),
        sponsorship_history=source.get("sponsorship_history", "unknown"),
        sources=list(source.get("research_sources", [])),
    )
