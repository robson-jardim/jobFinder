from __future__ import annotations

import logging
from datetime import date

from job_finder.eligibility import title_is_plausible
from job_finder.models import Job
from job_finder.normalization import (
    canonical_url,
    content_hash,
    job_identity,
    parse_date,
    plain_text,
    summarize,
    usable_requisition_ids,
)

from .http import HttpClient

LOGGER = logging.getLogger(__name__)
PAGE_SIZE = 20

# Workday's Candidate Experience Service backs each tenant's own careers site.
# The listing call returns coarse relative ages ("Posted 30+ Days Ago"), so the
# per-posting detail call is required to obtain the real startDate.
LIST_URL = "https://{tenant}.{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
# externalPath already begins with "/job/", so it is appended as-is.
DETAIL_URL = "https://{tenant}.{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{path}"
APPLY_URL = "https://{tenant}.{host}.myworkdayjobs.com/{site}{path}"

REMOTE_TYPES = {
    "remote": "remote",
    "fully remote": "remote",
    "hybrid": "hybrid",
    "on-site": "onsite",
    "onsite": "onsite",
}


def collect(company: dict, client: HttpClient, today: date) -> list[Job]:
    """Collect postings from a tenant's public Workday careers site.

    Required config keys: ``tenant``, ``site``. Optional ``host`` (defaults to
    ``wd1``) and ``search_text`` to narrow the listing at the source.
    """
    parts = {
        "tenant": company["tenant"],
        "site": company["site"],
        "host": company.get("host", "wd1"),
    }
    postings = _list_postings(company, client, parts)
    # The listing already carries the title, and every posting costs one extra
    # request to resolve its real posting date. Applying the title-only rules
    # first — keyword relevance and seniority — avoids spending hundreds of
    # requests per employer on roles that eligibility would discard anyway.
    rules = company.get("title_rules") or {}
    if rules.get("search_keywords"):
        relevant = [item for item in postings if title_is_plausible(item.get("title", ""), rules)]
        LOGGER.info(
            "%s: %d of %d listed titles can qualify",
            company["company"], len(relevant), len(postings),
        )
        postings = relevant
    trusted = usable_requisition_ids(
        (item.get("bulletFields") or [""])[0] for item in postings
    )
    jobs: list[Job] = []
    for item in postings:
        path = item.get("externalPath") or ""
        if not path:
            continue
        try:
            detail = client.get(DETAIL_URL.format(path=path, **parts)).json()
        except Exception as exc:  # one bad posting must not lose the whole board
            LOGGER.warning("%s: detail fetch failed for %s (%s)", company["company"], path, exc)
            continue
        info = detail.get("jobPostingInfo") or {}
        title = plain_text(info.get("title") or item.get("title", ""))
        location = plain_text(info.get("location") or item.get("locationsText", ""))
        description = plain_text(info.get("jobDescription", ""))
        raw_req = str(info.get("jobReqId") or (item.get("bulletFields") or [""])[0] or "").strip()
        req_id = raw_req if raw_req in trusted or _looks_like_req(raw_req) else ""
        job_url = canonical_url(info.get("externalUrl") or APPLY_URL.format(path=path, **parts))
        publication = parse_date(info.get("startDate"))
        jobs.append(
            Job(
                unique_id=job_identity(company["company"], title, location, job_url, req_id),
                company=company["company"],
                title=title,
                location=location,
                url=job_url,
                source="Workday tenant careers site (CxS API)",
                requisition_id=req_id,
                employment_type=info.get("timeType") or "Not confirmed",
                publication_date=publication,
                publication_date_confirmed=publication is not None,
                deadline=parse_date(info.get("endDate")),
                first_detected=today,
                last_verified=today,
                description=description,
                description_summary=summarize(description),
                etfs=list(company.get("etfs", [])),
                content_hash=content_hash(title, location, description),
                sources=[job_url],
            )
        )
        # Workday states the arrangement outright; trust it over text heuristics.
        arrangement = REMOTE_TYPES.get(str(info.get("remoteType") or "").strip().lower())
        if arrangement:
            jobs[-1].arrangement = arrangement
            jobs[-1].location = location or arrangement.title()
    return jobs


def _list_postings(company: dict, client: HttpClient, parts: dict) -> list[dict]:
    """Page through the listing endpoint up to the configured per-company cap."""
    limit = int(company.get("maximum_jobs", 100))
    url = LIST_URL.format(**parts)
    postings: list[dict] = []
    offset = 0
    while len(postings) < limit:
        payload = {
            "appliedFacets": {},
            "limit": PAGE_SIZE,
            "offset": offset,
            "searchText": company.get("search_text", ""),
        }
        batch = client.post_json(url, payload).json().get("jobPostings") or []
        postings.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return postings[:limit]


def _looks_like_req(value: str) -> bool:
    """Workday requisition IDs (R26-1377) are genuine per-posting identifiers."""
    return bool(value) and len(value) <= 40 and len(value.split()) == 1 and any(c.isdigit() for c in value)


def parse_response(company: dict, postings: list, details: dict, today: date) -> list[Job]:
    """Test seam: replay a recorded listing and its per-posting detail payloads."""

    class Stub:
        def post_json(self, _url, _payload):
            return _Response({"jobPostings": postings})

        def get(self, url):
            return _Response(details["/job" + url.split("/job", 1)[1]])

    class _Response:
        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    return collect(company, Stub(), today)
