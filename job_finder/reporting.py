from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from job_finder.insights import (
    company_highlights,
    hiring_themes,
    recommended_actions,
    sponsorship_summary,
)
from job_finder.models import Company, Job, RunStats


def render_report(
    jobs: list[Job],
    companies: dict[str, Company],
    stats: RunStats,
    removed: list[dict],
    output: str | Path,
    sample: bool = False,
) -> Path:
    template_dir = Path(__file__).parent / "templates"
    environment = Environment(
        loader=FileSystemLoader(template_dir),
        # The template suffix is .j2, so enable escaping explicitly.
        autoescape=True,
    )
    template = environment.get_template("report.html.j2")
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    html = template.render(
        jobs=jobs,
        companies=companies,
        stats=stats,
        removed=removed,
        etfs=["QQQ", "ARKQ", "VDE", "GRID"],
        states=sorted({job.state for job in jobs if job.state}),
        categories=sorted({job.category for job in jobs}),
        arrangements=sorted({job.arrangement for job in jobs}),
        sample=sample,
        top_jobs=jobs[:5],
        themes=hiring_themes(jobs),
        sponsorship=sponsorship_summary(jobs),
        actions=recommended_actions(jobs, stats),
        highlights=company_highlights(jobs, companies),
    )
    output_path.write_text(html, encoding="utf-8")
    return output_path
