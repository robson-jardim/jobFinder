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

POSTINGS_URL = "https://api.lever.co/v0/postings/{site}?mode=json"


def collect(company: dict, client: HttpClient, today: date) -> list[Job]:
    payload = client.get(POSTINGS_URL.format(site=company["board_token"])).json()
    trusted = usable_requisition_ids(item.get("id") for item in payload)
    jobs: list[Job] = []
    for item in payload:
        categories = item.get("categories") or {}
        location = categories.get("location", "")
        lists = " ".join(
            plain_text(content.get("content", "")) for content in item.get("lists", [])
        )
        description = " ".join(
            filter(
                None,
                [
                    plain_text(item.get("descriptionPlain", "")),
                    lists,
                    plain_text(item.get("additionalPlain", "")),
                ],
            )
        )
        raw_req = str(item.get("id") or "").strip()
        req_id = raw_req if raw_req in trusted else ""
        job_url = canonical_url(item.get("hostedUrl") or item.get("applyUrl") or "")
        # createdAt is the original posting timestamp, so the date is confirmed.
        publication = parse_date(item.get("createdAt"))
        jobs.append(
            Job(
                unique_id=job_identity(company["company"], item.get("text", ""), location, job_url, req_id),
                company=company["company"],
                title=plain_text(item.get("text", "")),
                location=plain_text(location),
                url=job_url,
                source="Lever official postings API",
                requisition_id=req_id,
                employment_type=categories.get("commitment", "Not confirmed"),
                publication_date=publication,
                publication_date_confirmed=publication is not None,
                first_detected=today,
                last_verified=today,
                description=description,
                description_summary=summarize(description),
                etfs=list(company.get("etfs", [])),
                content_hash=content_hash(item.get("text", ""), location, description),
                sources=[job_url],
            )
        )
    return jobs


def parse_response(company: dict, payload: list, today: date) -> list[Job]:
    class Stub:
        def get(self, _url):
            class Response:
                @staticmethod
                def json():
                    return payload
            return Response()
    return collect(company, Stub(), today)

