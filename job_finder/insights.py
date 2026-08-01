from __future__ import annotations

from collections import Counter

from job_finder.models import Company, Job

# Report themes mapped to the vocabulary that evidences them. A theme is only
# reported when the postings in this run actually support it.
THEMES = {
    "Semiconductors": ("semiconductor", "wafer", "fab", "asic", "silicon", "chip"),
    "Robotics and autonomous systems": ("robot", "autonomous", "perception", "motion control"),
    "Power grid modernisation": ("grid", "substation", "transmission", "distribution", "utility"),
    "Renewable and energy systems": ("solar", "wind", "renewable", "energy storage", "battery"),
    "Oil, gas and process energy": ("oil", "gas", "refinery", "upstream", "pipeline"),
    "Industrial automation": ("automation", "plc", "scada", "manufacturing execution"),
    "Data centres and AI hardware": ("data center", "data centre", "accelerator", "thermal design"),
    "Aerospace and defence": ("aerospace", "avionics", "satellite", "radar", "defense", "defence"),
    "Electronics manufacturing": ("smt", "yield", "assembly", "production line", "dfm"),
    "Embedded systems": ("embedded", "firmware", "microcontroller", "rtos"),
}


def hiring_themes(jobs: list[Job], limit: int = 5) -> list[dict]:
    """Themes evidenced by this run's postings, each with its supporting jobs."""
    counts: Counter = Counter()
    examples: dict[str, list[Job]] = {}
    for job in jobs:
        text = f"{job.title} {job.description}".lower()
        for theme, needles in THEMES.items():
            if any(needle in text for needle in needles):
                counts[theme] += 1
                examples.setdefault(theme, []).append(job)
    return [
        {"theme": theme, "count": count, "examples": examples[theme][:3]}
        for theme, count in counts.most_common(limit)
    ]


def sponsorship_summary(jobs: list[Job]) -> dict:
    """Counts by sponsorship classification, plus the notable restrictions."""
    counts = Counter(job.sponsorship for job in jobs)
    everify = Counter(job.everify for job in jobs)
    restricted = [job for job in jobs if job.restrictions]
    return {
        "counts": counts.most_common(),
        "everify": everify.most_common(),
        "restricted": restricted[:5],
        "restricted_total": len(restricted),
    }


def recommended_actions(jobs: list[Job], stats) -> list[str]:
    """Concrete next steps derived from what this run actually found."""
    if not jobs:
        return [
            "No qualifying openings were found. Check the source notices above, then "
            "run 'python main.py test-sources' to confirm each configured board responds."
        ]
    actions = [
        f"Apply to the top {min(5, len(jobs))} roles first; they carry the highest "
        "combined role, geography and work-authorization fit."
    ]
    unconfirmed = [job for job in jobs if not job.publication_date_confirmed]
    if unconfirmed:
        actions.append(
            f"{len(unconfirmed)} listing(s) have an unconfirmed publication date. "
            "Confirm the opening is still live before investing time in an application."
        )
    unknown_sponsorship = [job for job in jobs if job.sponsorship == "Unknown"]
    if unknown_sponsorship:
        actions.append(
            f"{len(unknown_sponsorship)} role(s) give no sponsorship signal. Ask the recruiter "
            "directly about E-Verify participation and future H-1B sponsorship."
        )
    fresh = [job for job in jobs if job.change_status == "new"]
    if fresh:
        actions.append(
            f"{len(fresh)} opening(s) are new since the previous report; apply to these early."
        )
    return actions


def company_highlights(jobs: list[Job], companies: dict[str, Company]) -> list[dict]:
    """Companies with the most qualifying openings in this run."""
    counts = Counter(job.company for job in jobs)
    return [
        {"company": companies.get(name), "name": name, "count": count}
        for name, count in counts.most_common(5)
        if companies.get(name)
    ]
