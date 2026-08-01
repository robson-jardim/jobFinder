from __future__ import annotations

import logging
from dataclasses import dataclass, field

from job_finder.collectors.http import HttpClient

LOGGER = logging.getLogger(__name__)

CONCEPT_URL = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/us-gaap/{tag}.json"

# Registrants tag revenue differently depending on their filing history, so the
# first tag that resolves is used.
REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
)


@dataclass
class RevenueTrend:
    points: list[tuple[int, float]] = field(default_factory=list)
    tag: str = ""
    source: str = ""

    @property
    def latest(self) -> tuple[int, float] | None:
        return self.points[-1] if self.points else None

    @property
    def growth(self) -> float | None:
        """Compound annual growth across the retrieved window, as a percentage."""
        if len(self.points) < 2:
            return None
        (first_year, first), (last_year, last) = self.points[0], self.points[-1]
        years = last_year - first_year
        if years <= 0 or first <= 0:
            return None
        return round(((last / first) ** (1 / years) - 1) * 100, 1)

    def describe(self) -> str:
        if not self.points:
            return "Not researched"
        year, value = self.points[-1]
        text = f"FY{year} revenue of ${value / 1e9:,.1f}B (XBRL tag {self.tag})"
        if self.growth is not None:
            direction = "growth" if self.growth >= 0 else "decline"
            text += (
                f"; {abs(self.growth)}% compound annual {direction} across "
                f"FY{self.points[0][0]}–FY{year}"
            )
        return text + "."

    def outlook(self) -> str:
        """A clearly labelled projection, never stated as fact."""
        if self.growth is None:
            return (
                "Analysis unavailable: not enough filed revenue history to describe a trend. "
                "Read the latest 10-K before drawing a conclusion."
            )
        if self.growth >= 8:
            shape = "sustained expansion, which usually widens early-career engineering hiring"
        elif self.growth >= 0:
            shape = "modest growth, which typically means steady rather than expanding headcount"
        else:
            shape = "contraction, which often precedes slower graduate hiring"
        return (
            f"Informed estimate, not a fact or a forecast: filed results show {shape}. "
            f"Extending the observed {self.growth}% compound annual change over five years "
            "assumes current conditions persist, which they may not. Verify against the "
            "latest 10-K and earnings call before relying on it."
        )


def revenue_trend(cik: str, client: HttpClient, years: int = 5) -> RevenueTrend:
    """Annual revenue from the registrant's own XBRL facts."""
    for tag in REVENUE_TAGS:
        url = CONCEPT_URL.format(cik=cik, tag=tag)
        try:
            payload = client.get(url).json()
        except Exception:
            continue
        units = (payload.get("units") or {}).get("USD") or []
        annual = {
            row["fy"]: float(row["val"])
            for row in units
            if row.get("form") == "10-K" and row.get("fp") == "FY"
            and row.get("start") and row.get("end") and row.get("fy")
        }
        if len(annual) >= 2:
            points = sorted(annual.items())[-years:]
            return RevenueTrend(points=points, tag=tag, source=url)
    LOGGER.info("No usable revenue concept found for CIK %s", cik)
    return RevenueTrend()
