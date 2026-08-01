from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from job_finder.analysis import fallback_company_profile
from job_finder.config import load_config, with_overrides
from job_finder.discovery import (
    as_yaml,
    audit_sources,
    discover,
    merge_into_config,
    summarize,
)
from job_finder.models import Job, RunStats, Salary
from job_finder.normalization import content_hash, job_identity
from job_finder.pipeline import Pipeline, build_client, resolve_path
from job_finder.reporting import render_report
from job_finder.storage import Database


def parser() -> argparse.ArgumentParser:
    # Global flags live on a shared parent so that `main.py --verbose run` and
    # `main.py run --verbose` behave identically. Declaring them separately on
    # the subparser would silently reset the root value to its default.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default="config.yaml")
    common.add_argument("--verbose", action="store_true")

    root = argparse.ArgumentParser(
        parents=[common], description="Electronic Engineering entry-level job finder"
    )
    subparsers = root.add_subparsers(dest="command", required=True)
    for name in ("run", "collect", "research", "report", "test-sources"):
        command = subparsers.add_parser(name, parents=[common])
        command.add_argument("--days", type=int)
        command.add_argument("--minimum-score", type=float)
        command.add_argument("--etf")
        command.add_argument("--state")
        command.add_argument("--company")
        command.add_argument("--output")
        command.add_argument(
            "--skip-llm",
            action="store_true",
            help="Accepted for scheduler compatibility. Analysis is deterministic, "
            "so this flag currently has no effect.",
        )
    sample = subparsers.add_parser("sample-report", parents=[common])
    sample.add_argument("--output", default="output/sample_job_report.html")

    found = subparsers.add_parser(
        "discover",
        parents=[common],
        help="Resolve current ETF holdings into candidate company_sources entries",
    )
    found.add_argument("--etf", help="Limit discovery to one ETF symbol")
    found.add_argument("--limit", type=int, help="Only examine the first N tickers")
    found.add_argument("--no-probe", action="store_true", help="Skip ATS board probing")
    found.add_argument(
        "--recheck",
        action="store_true",
        help="Re-probe companies already in the config instead of skipping them",
    )
    found.add_argument(
        "--audit",
        action="store_true",
        help="Re-check existing entries against the current identity rules and disable "
        "any that fail. Makes no network requests.",
    )
    found.add_argument(
        "--write", action="store_true", help="Merge new companies into the config file"
    )
    return root


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse args, letting a global given before the command survive the subparser.

    argparse re-applies a subparser's own defaults after the parent has run, so
    `main.py --verbose run` would otherwise reset verbose back to False.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    leading = argparse.ArgumentParser(add_help=False)
    leading.add_argument("--config")
    leading.add_argument("--verbose", action="store_true")
    given, _ = leading.parse_known_args(argv)
    namespace = parser().parse_args(argv)
    if given.config:
        namespace.config = given.config
    if given.verbose:
        namespace.verbose = True
    return namespace


def configure_logging(config: dict, verbose: bool) -> None:
    level = "DEBUG" if verbose else config.get("logging_level", "INFO")
    logging.basicConfig(
        level=getattr(logging, str(level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def execute(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    config = with_overrides(
        config,
        maximum_job_age_days=getattr(args, "days", None),
        minimum_score=getattr(args, "minimum_score", None),
    )
    configure_logging(config, bool(getattr(args, "verbose", False)))
    if args.command == "sample-report":
        path = generate_sample(config, args.output)
        print(f"Sample report written to {path}")
        return 0
    if args.command == "discover":
        return run_discovery(config, args)

    filters = {
        "etf": getattr(args, "etf", None),
        "state": getattr(args, "state", None),
        "company": getattr(args, "company", None),
    }
    if args.command == "report":
        return render_from_history(config, args, filters)

    pipeline = Pipeline(config)
    jobs = pipeline.collect(filters)
    if args.command == "collect":
        print(f"Collected {len(jobs)} raw jobs from {pipeline.stats.companies_searched} companies")
        return 0
    jobs = pipeline.analyze(jobs, filters)
    if args.command == "research":
        print(f"Analyzed {len(jobs)} qualifying jobs (deterministic fallback; optional LLM not required)")
        return 0
    if args.command == "test-sources":
        for error in pipeline.stats.source_errors:
            print(f"ERROR {error}")
        print(
            f"Checked {pipeline.stats.companies_searched} enabled sources; "
            f"{pipeline.stats.etf_holdings} ETF holdings retrieved; "
            f"{pipeline.stats.jobs_reviewed} postings collected; "
            f"{len(jobs)} qualifying"
        )
        if pipeline.stats.source_errors:
            return 1
        if not pipeline.stats.companies_searched:
            print("ERROR No company source is enabled, so nothing was checked.")
            return 1
        return 0
    pipeline.persist()
    output_value = getattr(args, "output", None) or config["report_output_path"]
    output = resolve_path(config, output_value)
    render_report(jobs, pipeline.companies, pipeline.stats, pipeline.removed, output)
    print(f"Report written to {output}")
    return 0


def render_from_history(config: dict, args: argparse.Namespace, filters: dict) -> int:
    """Re-render the report from stored results without contacting any source."""
    database = Database(resolve_path(config, config["database_path"]))
    jobs = [Job.from_dict(snapshot) for snapshot in database.snapshots()]
    if filters.get("state"):
        jobs = [job for job in jobs if job.state == filters["state"]]
    if filters.get("etf"):
        jobs = [job for job in jobs if filters["etf"] in job.etfs]
    if filters.get("company"):
        jobs = [job for job in jobs if filters["company"].lower() in job.company.lower()]
    jobs = [job for job in jobs if job.score >= float(config["minimum_score"])]
    jobs.sort(key=lambda item: (-item.score, item.company, item.title))

    companies = {
        item["company"]: fallback_company_profile(item)
        for item in config.get("company_sources", [])
        if item.get("us_headquartered") is True
    }
    stats = RunStats(
        generated_at=datetime.now().astimezone(),
        companies_searched=len({job.company for job in jobs}),
        jobs_reviewed=len(jobs),
        qualifying_jobs=len(jobs),
        newly_identified=sum(job.change_status == "new" for job in jobs),
        source_errors=["Rendered from stored history; no source was contacted in this run."],
    )
    output = resolve_path(config, getattr(args, "output", None) or config["report_output_path"])
    render_report(jobs, companies, stats, [], output)
    print(f"Report written to {output} from {len(jobs)} stored jobs")
    return 0


def audit_existing_sources(config_path: str) -> int:
    """Re-check written entries against the current identity rules, offline."""
    import yaml

    path = Path(config_path)
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    sources = document.get("company_sources") or []
    problems = audit_sources(sources)
    if not problems:
        print(f"All {len(sources)} entries satisfy the current identity rules.")
        return 0
    for source, reason in problems:
        was_enabled = source.get("enabled")
        source["enabled"] = False
        source["confirm_before_enabling"] = reason
        state = "disabled" if was_enabled else "already disabled"
        print(f"  {source.get('ticker', '?'):6} {source.get('company', '?')[:38]:38} {state}: {reason}")
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"\n{len(problems)} entr{'y' if len(problems) == 1 else 'ies'} disabled in {config_path}.")
    return 0


def run_discovery(config: dict, args: argparse.Namespace) -> int:
    """Turn current ETF holdings into candidate company_sources entries."""
    if args.audit:
        return audit_existing_sources(args.config)
    symbols = [args.etf] if args.etf else list(config.get("etfs", []))
    client = build_client(config)
    known = set()
    if not args.recheck:
        known = {
            str(item.get("ticker", "")).upper()
            for item in config.get("company_sources", [])
            if item.get("ticker")
        }
        if known:
            print(f"Skipping {len(known)} companies already in {args.config}; --recheck re-probes them.")
    candidates, errors = discover(
        symbols, client, config, limit=args.limit, probe=not args.no_probe, known_tickers=known
    )
    for error in errors:
        print(f"ERROR {error}")
    groups = summarize(candidates)

    print(
        f"\n{len(candidates)} holdings examined · {len(groups['verified'])} verified boards · "
        f"{len(groups['unverified'])} boards needing confirmation · "
        f"{len(groups['no_board'])} US-headquartered without one · "
        f"{len(groups['foreign'])} not US-headquartered"
    )
    if groups["verified"]:
        print("\nVerified — enabled automatically:")
        for item in groups["verified"]:
            print(f"  {item.ticker:6} {item.company} → {item.ats}:{item.board_token}")
    if groups["unverified"]:
        print("\nFound a board but could not confirm it belongs to the company — left disabled:")
        for item in groups["unverified"]:
            print(f"  {item.ticker:6} {item.company} → {item.ats}:{item.board_token}\n         {item.note}")

    if args.write:
        added = merge_into_config(args.config, candidates)
        print(
            f"\nAdded {added} companies to {args.config}. "
            f"{len(groups['verified'])} are enabled; the rest need review."
        )
    elif groups["verified"] or groups["unverified"]:
        print("\n# Paste into config.yaml (review every field first):\n")
        print(as_yaml(groups["verified"] + groups["unverified"]))
    if errors and not candidates:
        return 1
    return 0


def generate_sample(config: dict, output: str) -> Path:
    today = date.today()
    source = {
        "company": "Sample Semiconductor Corporation",
        "ticker": "SAMP",
        "headquarters": "Austin, TX",
        "us_headquartered": True,
        "industry": "Semiconductors",
        "mission": "Sample mission: improve energy efficiency through mixed-signal devices.",
        "etfs": ["QQQ", "ARKQ"],
        "growth_drivers": ["Sample: electrification", "Sample: data-center power demand"],
        "risks": ["Sample: semiconductor cyclicality"],
        "career_assessment": "Sample analysis: broad lab exposure and mentorship should be confirmed.",
        "five_year_outlook": "Sample informed estimate: product demand may expand; not a factual forecast.",
        "sponsorship_history": "moderate",
        "everify": "unknown",
        "great_place_rating": "Promising — verify",
    }
    pipeline = Pipeline({**config, "company_sources": [source]}, today=today)
    job_url = "https://example.com/sample-not-a-live-job"
    job = Job(
        unique_id=job_identity(source["company"], "Electronics Engineer I", "Austin, TX", job_url, "SAMPLE-001"),
        company=source["company"],
        title="Electronics Engineer I [SAMPLE]",
        location="Austin, TX",
        city="Austin",
        state="TX",
        url=job_url,
        source="Clearly labeled sample fixture",
        requisition_id="SAMPLE-001",
        publication_date=today - timedelta(days=2),
        publication_date_confirmed=True,
        first_detected=today,
        last_verified=today,
        description="Entry-level electronics role using PCB design, embedded C, oscilloscopes, Python, validation, and hardware debugging.",
        description_summary="Sample role designing and validating mixed-signal hardware. This is not a live opening.",
        etfs=["QQQ", "ARKQ"],
        salary=Salary(75000, 92000, employer_published=True, source="Sample fixture", confidence="High"),
        content_hash=content_hash("Electronics Engineer I", "Austin, TX", "sample description"),
        sources=[job_url],
    )
    pipeline.stats.companies_searched = 1
    pipeline.stats.jobs_reviewed = 1
    jobs = pipeline.analyze([job])
    pipeline.stats.newly_identified = len(jobs)
    destination = resolve_path(config, output)
    return render_report(jobs, pipeline.companies, pipeline.stats, [], destination, sample=True)


if __name__ == "__main__":
    try:
        raise SystemExit(execute(parse_arguments()))
    except KeyboardInterrupt:
        sys.exit(130)
    except FileNotFoundError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        sys.exit(2)

