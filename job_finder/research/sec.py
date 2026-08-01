from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from job_finder.collectors.http import HttpClient

LOGGER = logging.getLogger(__name__)

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"

# The SEC asks automated clients to identify themselves with a contact address.
DEFAULT_CONTACT = "job-finder-operator@example.com"

# Filings that carry the business narrative the report needs.
NARRATIVE_FORMS = ("10-K", "10-Q", "8-K", "DEF 14A")

US_TERRITORIES = {
    "AL","AK","AZ","AR","CA","CO","CT","DE","DC","FL","GA","HI","ID","IL","IN","IA","KS","KY",
    "LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ","NM","NY","NC","ND","OH",
    "OK","OR","PA","RI","SC","SD","TN","TX","UT","VT","VA","WA","WV","WI","WY","PR","VI","GU",
}


@dataclass
class Filing:
    form: str
    filed: str
    url: str


@dataclass
class SecProfile:
    ticker: str
    cik: str = ""
    name: str = ""
    city: str = ""
    state: str = ""
    country: str = ""
    industry: str = "Not confirmed"
    us_headquartered: bool = False
    filings: list[Filing] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)

    @property
    def headquarters(self) -> str:
        parts = [part for part in (self.city.title() if self.city else "", self.state) if part]
        return ", ".join(parts) or "Not confirmed"


def user_agent(config: dict | None = None) -> str:
    contact = (
        os.getenv("SEC_CONTACT_EMAIL")
        or (config or {}).get("contact_email")
        or DEFAULT_CONTACT
    )
    return f"ElectronicEngineeringJobFinder/1.0 ({contact})"


def client_for(config: dict | None, template: HttpClient) -> HttpClient:
    """An HttpClient that identifies itself the way the SEC asks clients to."""
    return HttpClient(
        timeout=template.timeout,
        cache_dir=template.cache_dir,
        cache_ttl_seconds=max(template.cache_ttl_seconds, 86_400),
        delay_seconds=max(template.delay_seconds, 0.2),
        user_agent=user_agent(config),
    )


def ticker_map(client: HttpClient) -> dict[str, dict]:
    """Map upper-case ticker to {cik, name} using the SEC's published index."""
    payload = client.get(TICKER_MAP_URL).json()
    rows = payload.values() if isinstance(payload, dict) else payload
    return {
        str(row["ticker"]).upper(): {
            "cik": str(row["cik_str"]).zfill(10),
            "name": row.get("title", ""),
        }
        for row in rows
        if row.get("ticker")
    }


def profile(ticker: str, client: HttpClient, index: dict[str, dict] | None = None) -> SecProfile:
    """Registrant details for a ticker, including a verified headquarters."""
    index = index if index is not None else ticker_map(client)
    entry = index.get(ticker.upper())
    if not entry:
        return SecProfile(ticker=ticker.upper())
    cik = entry["cik"]
    data = client.get(SUBMISSIONS_URL.format(cik=cik)).json()
    business = (data.get("addresses") or {}).get("business") or {}
    state = (business.get("stateOrCountry") or "").upper()
    return SecProfile(
        ticker=ticker.upper(),
        cik=cik,
        name=data.get("name") or entry["name"],
        city=business.get("city") or "",
        state=state,
        country="US" if state in US_TERRITORIES else state,
        industry=data.get("sicDescription") or "Not confirmed",
        us_headquartered=state in US_TERRITORIES,
        filings=recent_filings(data, cik),
        sources=[SUBMISSIONS_URL.format(cik=cik)],
    )


def recent_filings(submissions: dict, cik: str, limit: int = 8) -> list[Filing]:
    """The most recent narrative filings, newest first, with resolvable links."""
    recent = (submissions.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    filings: list[Filing] = []
    for index, form in enumerate(forms):
        if form not in NARRATIVE_FORMS:
            continue
        accession = (recent.get("accessionNumber") or [""] * len(forms))[index]
        document = (recent.get("primaryDocument") or [""] * len(forms))[index]
        filings.append(
            Filing(
                form=form,
                filed=(recent.get("filingDate") or [""] * len(forms))[index],
                url=FILING_URL.format(
                    cik=str(int(cik)), accession=accession.replace("-", ""), document=document
                ),
            )
        )
        if len(filings) >= limit:
            break
    return filings
