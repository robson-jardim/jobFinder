from __future__ import annotations

from datetime import date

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

BOARD_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"


def collect(company: dict, client: HttpClient, today: date) -> list[Job]:
    payload = client.get(BOARD_URL.format(token=company["board_token"])).json()
    items = payload.get("jobs", [])
    # Validate requisition values against the whole board before trusting any of
    # them: a value repeated across postings is boilerplate, not an identifier.
    trusted = usable_requisition_ids(item.get("requisition_id") for item in items)
    jobs: list[Job] = []
    for item in items:
        location = (item.get("location") or {}).get("name", "")
        description = plain_text(item.get("content", ""))
        raw_req = str(item.get("requisition_id") or "").strip()
        req_id = raw_req if raw_req in trusted else ""
        job_url = canonical_url(item.get("absolute_url", ""))
        # first_published is the original posting date. updated_at only records
        # the last edit, so a months-old repost would otherwise look brand new.
        publication = parse_date(item.get("first_published"))
        confirmed = publication is not None
        if publication is None:
            publication = parse_date(item.get("updated_at"))
        jobs.append(
            Job(
                unique_id=job_identity(company["company"], item.get("title", ""), location, job_url, req_id),
                company=company["company"],
                title=plain_text(item.get("title", "")),
                location=plain_text(location),
                url=job_url,
                source="Greenhouse official board API",
                requisition_id=req_id,
                publication_date=publication,
                publication_date_confirmed=confirmed,
                deadline=parse_date(item.get("application_deadline")),
                first_detected=today,
                last_verified=today,
                description=description,
                description_summary=summarize(description),
                etfs=list(company.get("etfs", [])),
                content_hash=content_hash(item.get("title", ""), location, description),
                sources=[job_url],
            )
        )
    return jobs


def parse_response(company: dict, payload: dict, today: date) -> list[Job]:
    class Stub:
        def get(self, _url):
            class Response:
                @staticmethod
                def json():
                    return payload
            return Response()
    return collect(company, Stub(), today)

