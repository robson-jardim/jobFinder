from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from job_finder.analysis import (
    classify_sponsorship,
    extract_job_facts,
    fallback_company_profile,
    tailor_resume,
)
from job_finder.collectors import greenhouse, lever, workday
from job_finder.collectors.etf_holdings import collect_holdings
from job_finder.collectors.http import HttpClient
from job_finder.eligibility import evaluate
from job_finder.models import Job, RunStats
from job_finder.normalization import canonical_url, normalized
from job_finder.research import sec
from job_finder.research.company_profile import research_company
from job_finder.research.salary import estimate_salary
from job_finder.scoring import score_job
from job_finder.storage import Database, repost_key

LOGGER = logging.getLogger(__name__)
COLLECTORS: dict[str, Callable] = {
    "greenhouse": greenhouse.collect,
    "lever": lever.collect,
    "workday": workday.collect,
}


def build_client(config: dict) -> HttpClient:
    retry = config.get("retry", {})
    cache = config.get("cache", {})
    cache_dir = None
    if cache.get("enabled", True):
        cache_dir = resolve_path(config, cache.get("directory", "output/cache"))
    return HttpClient(
        timeout=int(config.get("request_timeout_seconds", 20)),
        attempts=int(retry.get("attempts", 3)),
        cache_dir=cache_dir,
        cache_ttl_seconds=int(cache.get("ttl_seconds", 3600)),
        delay_seconds=float(config.get("request_delay_seconds", 1.0)),
        respect_robots=bool(config.get("respect_robots", True)),
    )


class Pipeline:
    def __init__(self, config: dict, today: date | None = None):
        self.config = config
        self.today = today or date.today()
        self.http = build_client(config)
        self.companies = {
            item["company"]: fallback_company_profile(item)
            for item in config.get("company_sources", [])
            if item.get("us_headquartered") is True
        }
        self.researched = False
        self.jobs: list[Job] = []
        self.removed: list[dict] = []
        self.salary_history: list[dict] = []
        self.stats = RunStats(generated_at=datetime.now().astimezone())

    def collect(self, filters: dict | None = None) -> list[Job]:
        filters = filters or {}
        holdings, holdings_errors = collect_holdings(
            self.config.get("etfs", []), self.http, self.config
        )
        self.stats.source_errors.extend(holdings_errors)
        self.stats.etf_holdings = len(holdings)
        membership: dict[str, list[str]] = {}
        for holding in holdings:
            membership.setdefault(holding.ticker.upper(), []).append(holding.etf)
        maximum = int(self.config.get("maximum_jobs_per_company", 100))
        enabled = 0
        for source in self.config.get("company_sources", []):
            if not source.get("enabled", True) or not source.get("us_headquartered"):
                continue
            enabled += 1
            if filters.get("company") and filters["company"].lower() not in source["company"].lower():
                continue
            if filters.get("etf") and filters["etf"] not in source.get("etfs", []):
                continue
            self.stats.companies_searched += 1
            ticker = source.get("ticker", "").upper()
            # Copy so a runtime ETF membership never mutates the loaded config.
            request = {
                **source,
                "etfs": sorted(set(source.get("etfs", []) + membership.get(ticker, []))),
                "maximum_jobs": maximum,
                # Lets a collector skip detail requests for titles that cannot qualify.
                "title_rules": {
                    key: self.config.get(key, [])
                    for key in ("search_keywords", "excluded_title_terms", "entry_level_terms")
                },
            }
            collector = COLLECTORS.get(str(source.get("ats", "")).lower())
            if not collector:
                message = (
                    f"{source['company']}: unsupported or missing ATS configuration "
                    f"(expected one of {', '.join(sorted(COLLECTORS))})"
                )
                LOGGER.warning(message)
                self.stats.source_errors.append(message)
                continue
            try:
                company_jobs = collector(request, self.http, self.today)
                LOGGER.info("%s: %d postings retrieved", source["company"], len(company_jobs))
                self.jobs.extend(company_jobs[:maximum])
            except Exception as exc:
                message = f"{source['company']}: {exc}"
                LOGGER.exception("Job source failed")
                self.stats.source_errors.append(message)
        if not enabled:
            self.stats.source_errors.append(
                "No company sources are enabled. Run 'python main.py discover --write' or set "
                "enabled: true on a company in config.yaml."
            )
        self.stats.jobs_reviewed = len(self.jobs)
        return self.jobs

    def research(self, names: set[str] | None = None) -> dict:
        """Enrich companies from public filings. Failures are per-company.

        Only companies that actually returned postings are researched; there is
        no point spending SEC requests on an employer with nothing to report.
        """
        if self.researched or not self.config.get("research", {}).get("enabled", True):
            return self.companies
        self.researched = True
        sec_client = sec.client_for(self.config, self.http)
        try:
            index = sec.ticker_map(sec_client)
        except Exception as exc:
            message = f"SEC ticker index unavailable ({exc}); company research is limited"
            LOGGER.warning(message)
            self.stats.source_errors.append(message)
            index = {}
        wanted = [
            source for source in self.config.get("company_sources", [])
            if names is None or source.get("company") in names
        ]
        LOGGER.info("Researching %d companies with postings", len(wanted))
        for source in wanted:
            company = self.companies.get(source.get("company"))
            if company is None:
                continue
            try:
                research_company(source, company, self.http, self.config, self.today, index)
            except Exception as exc:
                message = f"{company.name}: company research failed ({exc})"
                LOGGER.warning(message)
                self.stats.source_errors.append(message)
        return self.companies

    def analyze(self, jobs: list[Job] | None = None, filters: dict | None = None) -> list[Job]:
        jobs = jobs if jobs is not None else self.jobs
        filters = filters or {}
        self.research({job.company for job in jobs})
        history = self._history()
        eligible: list[Job] = []
        kept: dict[str, Job] = {}
        for job in jobs:
            company = self.companies.get(job.company)
            if company is None or not company.us_headquartered:
                continue
            evaluate(job, self.config, self.today)
            if filters.get("state") and job.state != filters["state"]:
                continue

            # Collapse duplicates before scoring so the surviving record carries
            # the count. Requisition ID, canonical URL, and a normalised
            # company/title/location signature are all consulted.
            key = self._duplicate_key(job)
            if key in kept:
                kept[key].duplicates_collapsed += 1
                self.stats.duplicates_collapsed += 1
                continue
            kept[key] = job

            previous = history.get(repost_key(job.company, job.title, job.location))
            if previous and previous["unique_id"] != job.unique_id:
                job.is_repost = True
                job.cautions.append(
                    f"A matching opening was first detected on {previous['first_detected']}; "
                    "this may be a repost rather than a new requisition"
                )

            classify_sponsorship(job, company)
            extract_job_facts(job)
            estimate_salary(job, history_salaries=self.salary_history)
            tailor_resume(job)
            score_job(job, company, self.config, self.today)
            if not job.disqualified and job.score >= float(self.config["minimum_score"]):
                eligible.append(job)
        self.jobs = sorted(eligible, key=lambda item: (-item.score, item.company, item.title))
        self.stats.qualifying_jobs = len(self.jobs)
        return self.jobs

    def _duplicate_key(self, job: Job) -> str:
        """Signature for collapsing duplicates.

        Company, title and location rather than requisition ID: employers often
        post the same opening under several requisitions, and from the
        candidate's side those are one job to apply to. The surviving record
        carries the collapsed count.
        """
        return repost_key(job.company, job.title, job.location)

    def _history(self) -> dict[str, dict]:
        """Prior records, used to recognise reposts. Absent history is not an error."""
        try:
            database = Database(resolve_path(self.config, self.config["database_path"]))
            self.salary_history = database.salary_observations()
            return database.history_keys()
        except Exception as exc:
            LOGGER.warning("Job history unavailable (%s); repost detection is skipped", exc)
            self.salary_history = []
            return {}

    def persist(self) -> None:
        database = Database(resolve_path(self.config, self.config["database_path"]))
        self.jobs, self.removed = database.upsert(self.jobs, self.today)
        self.stats.newly_identified = sum(job.is_new for job in self.jobs)
        self.stats.removed_jobs = len(self.removed)
        database.record_run(self.today, self.stats.jobs_reviewed, self.stats.qualifying_jobs)


def resolve_path(config: dict, value: str) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return Path(config["_config_dir"]) / path
