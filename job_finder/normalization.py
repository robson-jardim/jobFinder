from __future__ import annotations

import hashlib
import html
import re
from collections import Counter
from datetime import date, datetime, timezone
from typing import Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dateutil import parser

TRACKING_PARAMETERS = {"source", "src", "ref", "referrer", "gh_src", "lever-source"}

# Applicant-tracking systems frequently return a constant human-readable string
# in the requisition field instead of an identifier. Greenhouse tenants commonly
# return "See Opening ID" for every posting on the board, so a requisition value
# is only trustworthy after it survives these checks.
PLACEHOLDER_REQUISITION = re.compile(
    r"\b(see|opening|posting|refer|none|n/?a|tbd|null|various|multiple)\b", re.I
)


def plain_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def normalized(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", plain_text(value).lower()).strip()


def summarize(value: str, limit: int = 500) -> str:
    """Trim a description to whole sentences so the report never cuts mid-word."""
    text = plain_text(value)
    if len(text) <= limit:
        return text
    summary = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len(summary) + len(sentence) + 1 > limit:
            break
        summary = f"{summary} {sentence}".strip()
    if summary:
        return summary
    return text[:limit].rsplit(" ", 1)[0] + "…"


def canonical_url(value: str) -> str:
    parts = urlsplit(value)
    query = [
        (key, val)
        for key, val in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMETERS and not key.lower().startswith("utm_")
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def parse_date(value: object) -> date | None:
    if value in (None, "", 0):
        return None
    try:
        if isinstance(value, (int, float)):
            # Lever timestamps are milliseconds.
            seconds = float(value) / 1000 if float(value) > 10_000_000_000 else float(value)
            return datetime.fromtimestamp(seconds, tz=timezone.utc).date()
        return parser.parse(str(value)).date()
    except (ValueError, TypeError, OverflowError):
        return None


def content_hash(*values: str) -> str:
    body = "\x1f".join(normalized(value) for value in values)
    return hashlib.sha256(body.encode()).hexdigest()


def valid_requisition_id(value: object) -> bool:
    """Reject boilerplate that an ATS returns in place of a real requisition ID."""
    text = str(value or "").strip()
    if not text or PLACEHOLDER_REQUISITION.search(text):
        return False
    # Real requisition identifiers are compact tokens containing a number,
    # not sentences or descriptive phrases.
    return len(text) <= 40 and len(text.split()) <= 2 and bool(re.search(r"\d", text))


def usable_requisition_ids(values: Iterable[object]) -> set[str]:
    """Return the requisition values in a batch that are safe to treat as identifiers.

    A value shared by two or more postings from the same board is boilerplate no
    matter how well-formed it looks, so it is discarded.
    """
    candidates = [str(value or "").strip() for value in values]
    counts = Counter(normalized(item) for item in candidates if valid_requisition_id(item))
    return {
        item
        for item in candidates
        if valid_requisition_id(item) and counts[normalized(item)] == 1
    }


def job_identity(
    company: str, title: str, location: str, url: str, requisition_id: str = ""
) -> str:
    """Stable identity for a posting.

    The canonical application URL is preferred because it is unique by
    construction. A requisition ID is used only when no URL is available and the
    value survives ``valid_requisition_id``.
    """
    if url:
        basis = f"{normalized(company)}|url|{canonical_url(url)}"
    elif valid_requisition_id(requisition_id):
        basis = f"{normalized(company)}|req|{normalized(requisition_id)}"
    else:
        basis = "|".join(map(normalized, (company, title, location)))
    return hashlib.sha256(basis.encode()).hexdigest()

