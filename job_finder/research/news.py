from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from job_finder.collectors.http import HttpClient
from job_finder.normalization import plain_text
from job_finder.research.sec import Filing

LOGGER = logging.getLogger(__name__)

FORM_MEANING = {
    "10-K": "Annual report",
    "10-Q": "Quarterly results",
    "8-K": "Material announcement",
    "DEF 14A": "Proxy statement",
}


def recent_announcements(filings: list[Filing], today: date, months: int = 6) -> list[str]:
    """Cited, dated announcements drawn from the company's own filings.

    Filings are used rather than press coverage because they are structured,
    attributable, and published by the company itself. Nothing is paraphrased
    beyond the form's standard meaning.
    """
    cutoff = today - timedelta(days=months * 31)
    items = []
    for filing in filings:
        try:
            filed = date.fromisoformat(filing.filed)
        except (ValueError, TypeError):
            continue
        if filed < cutoff:
            continue
        label = FORM_MEANING.get(filing.form, filing.form)
        items.append(f"{filed.isoformat()} — {label} ({filing.form}): {filing.url}")
    return items


def feed_headlines(url: str, client: HttpClient, limit: int = 5) -> list[str]:
    """Headlines from a company's own investor-relations RSS feed, when configured.

    Only titles and links are taken; no page content is fetched or interpreted.
    """
    try:
        text = client.get(url).text
    except Exception as exc:
        LOGGER.info("News feed unavailable for %s: %s", url, exc)
        return []
    headlines = []
    for item in re.findall(r"<item\b.*?</item>", text, re.S | re.I)[:limit]:
        title = re.search(r"<title>(.*?)</title>", item, re.S | re.I)
        link = re.search(r"<link>(.*?)</link>", item, re.S | re.I)
        published = re.search(r"<pubDate>(.*?)</pubDate>", item, re.S | re.I)
        if not title:
            continue
        parts = [plain_text(title.group(1))]
        if published:
            parts.insert(0, plain_text(published.group(1)))
        if link:
            parts.append(plain_text(link.group(1)))
        headlines.append(" — ".join(parts))
    return headlines
