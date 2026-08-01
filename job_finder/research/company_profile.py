from __future__ import annotations

import logging
from datetime import date

from job_finder.collectors.http import HttpClient
from job_finder.models import Company
from job_finder.research import financials, news, sec, sponsorship

LOGGER = logging.getLogger(__name__)


def research_company(
    source: dict,
    base: Company,
    client: HttpClient,
    config: dict,
    today: date,
    index: dict[str, dict] | None = None,
) -> Company:
    """Enrich a configured company with evidence from public filings.

    Every field is either taken from a filing (with its URL recorded) or left at
    the configured value. Nothing is inferred beyond the five-year outlook, which
    is labelled as an estimate wherever it appears.
    """
    ticker = str(source.get("ticker") or "").strip()
    if not ticker:
        return base

    sec_client = sec.client_for(config, client)
    try:
        profile = sec.profile(ticker, sec_client, index)
    except Exception as exc:
        LOGGER.warning("%s: SEC research unavailable (%s)", base.name, exc)
        profile = None

    if profile and profile.cik:
        base.headquarters = profile.headquarters
        base.us_headquartered = profile.us_headquartered
        if base.industry in ("", "Not confirmed"):
            base.industry = profile.industry
        base.sources = _merge(base.sources, profile.sources)
        base.recent_news = _merge(
            base.recent_news, news.recent_announcements(profile.filings, today)
        )
        try:
            trend = financials.revenue_trend(profile.cik, sec_client)
        except Exception as exc:
            LOGGER.warning("%s: revenue history unavailable (%s)", base.name, exc)
            trend = financials.RevenueTrend()
        if trend.points:
            base.recent_performance = trend.describe()
            base.five_year_outlook = trend.outlook()
            base.sources = _merge(base.sources, [trend.source])
            base.growth_drivers = base.growth_drivers or _drivers(trend, base)

    feed = source.get("news_feed")
    if feed:
        base.recent_news = _merge(base.recent_news, news.feed_headlines(feed, client))

    evidence = sponsorship.evidence_for(base.name, config)
    if evidence.sources:
        base.everify = evidence.everify
        base.sponsorship_history = evidence.history
        base.sponsorship_assessment = evidence.describe()
        base.sources = _merge(base.sources, evidence.sources)

    base.career_assessment = base.career_assessment or "Insufficient verified evidence to rate."
    base.great_place_rating = _rating(base)
    return base


def _drivers(trend: financials.RevenueTrend, company: Company) -> list[str]:
    drivers = []
    if trend.growth is not None and trend.growth > 0:
        drivers.append(
            f"Filed revenue rose at {trend.growth}% compound annually across "
            f"FY{trend.points[0][0]}–FY{trend.points[-1][0]} (from the company's own XBRL facts)"
        )
    if company.industry not in ("", "Not confirmed"):
        drivers.append(f"Registrant's reported industry: {company.industry}")
    return drivers


def _rating(company: Company) -> str:
    """A transparent rating built only from evidence actually retrieved."""
    evidence = sum(
        [
            bool(company.recent_news),
            company.recent_performance not in ("", "Not researched"),
            company.everify == "yes",
            company.sponsorship_history in ("high", "moderate"),
        ]
    )
    if evidence >= 3:
        return "Promising on the retrieved evidence — verify directly"
    if evidence >= 1:
        return "Partial evidence — verify directly"
    return "Not rated — no evidence retrieved"


def _merge(existing: list[str], additions: list[str]) -> list[str]:
    merged = list(existing)
    for item in additions:
        if item and item not in merged:
            merged.append(item)
    return merged
