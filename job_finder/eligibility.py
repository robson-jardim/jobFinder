from __future__ import annotations

import re
from datetime import date, timedelta

from job_finder.analysis import electronics_signals
from job_finder.models import Job
from job_finder.normalization import normalized

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE",
    "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
    "district of columbia": "DC", "washington dc": "DC",
}
STATE_CODES = set(STATE_NAMES.values())
# Longest first so "west virginia" wins over "virginia" and "washington dc"
# wins over "washington".
STATE_NAMES_BY_LENGTH = sorted(STATE_NAMES.items(), key=lambda item: -len(item[0]))

DISQUALIFYING = {
    "citizenship": [
        r"\bu\.?s\.? citizen(?:ship)? required\b",
        r"\bmust be (?:a )?u\.?s\.? citizen\b",
        r"\bpermanent residents? only\b",
    ],
    "clearance": [r"\bactive (?:secret|top secret|ts/sci) clearance\b"],
}

HYBRID_TOKEN = re.compile(r"\bhybrid\b", re.I)
REMOTE_TOKEN = re.compile(r"\b(remote|virtual|work from home|anywhere|telecommute)\b", re.I)
# Description text needs an anchored phrase. Electronics descriptions are full of
# "remote sensing", "remote I/O" and "remote terminal unit", none of which say
# anything about where the employee sits.
HYBRID_PHRASE = re.compile(
    r"\bhybrid\s+(?:work|schedule|role|position|model|arrangement|environment|setup)\b"
    r"|\bwork\s+(?:model|arrangement|schedule):?\s*hybrid\b",
    re.I,
)
REMOTE_PHRASE = re.compile(
    r"\b(?:fully|100%|entirely|permanently)\s+remote\b"
    r"|\bremote\s+(?:position|role|opportunity|employee|job|worker)\b"
    r"|\bwork\s+(?:location|arrangement|model|setting):?\s*remote\b"
    r"|\bthis\s+(?:is\s+a|role\s+is\s+a?)\s*remote\b"
    r"|\bremote[-\s]first\b|\btelecommut\w+\b",
    re.I,
)
# A US location must be positively evidenced. Listing every foreign country
# would be open-ended and would fail silently on the one that was missed.
UNITED_STATES_HINT = re.compile(
    r"\b(u\.?s\.?a?|united states|usa)\b|\bremote\s*[-–,]?\s*(us|usa|united states)\b", re.I
)

RESIDENCY_REQUIREMENT = re.compile(
    r"\b(?:must|required to|need to)\s+(?:reside|live|be located|be based)\s+"
    r"(?:in|within)\s+(?:the\s+)?([A-Za-z .]{3,30})",
    re.I,
)


def normalize_location(location: str) -> str:
    """Lowercase with punctuation reduced to spaces, so 'D.C.' becomes 'dc'."""
    collapsed = re.sub(r"\b([A-Za-z])\.\s*([A-Za-z])\.", r"\1\2", location or "")
    return re.sub(r"[^a-z0-9]+", " ", collapsed.lower()).strip()


def extract_state(location: str) -> str:
    """Resolve a US state code from a free-text location.

    An explicit two-letter code is the strongest signal, so it is checked first;
    otherwise the longest matching state name wins. Codes that are not US states
    (for example Canadian provinces) are rejected.
    """
    text = re.sub(r"\b([A-Za-z])\.\s*([A-Za-z])\.", r"\1\2", location or "")
    for candidate in re.findall(r"(?:,\s*|\b)([A-Za-z]{2})(?=\b|\d)", text):
        if candidate.upper() in STATE_CODES and candidate.upper() == candidate:
            return candidate.upper()
    lowered = f" {normalize_location(location)} "
    for name, code in STATE_NAMES_BY_LENGTH:
        if f" {name} " in lowered:
            return code
    return ""


def extract_city(location: str) -> str:
    """Take the segment before the first separator when it is not a state name."""
    head = re.split(r"[,/|;]|\s+-\s+", (location or "").strip())[0].strip()
    if not head or normalize_location(head) in STATE_NAMES:
        return ""
    if head.upper() in STATE_CODES or REMOTE_TOKEN.fullmatch(head):
        return ""
    return head


def in_united_states(location: str, state: str) -> bool:
    """True only with positive evidence: a resolved US state, or explicit US text."""
    return bool(state) or bool(UNITED_STATES_HINT.search(location or ""))


def classify_arrangement(job: Job) -> str:
    """Trust structured location/title text; require anchored phrasing elsewhere."""
    signal = f"{job.location} {job.title}"
    if HYBRID_TOKEN.search(signal):
        return "hybrid"
    if REMOTE_TOKEN.search(signal):
        return "remote"
    if HYBRID_PHRASE.search(job.description):
        return "hybrid"
    if REMOTE_PHRASE.search(job.description):
        return "remote"
    return "onsite"


def required_residence_states(text: str) -> set[str]:
    """States a remote posting says the employee must live in."""
    found = set()
    for match in RESIDENCY_REQUIREMENT.finditer(text):
        state = extract_state(match.group(1)) or STATE_NAMES.get(
            normalize_location(match.group(1))
        )
        if state:
            found.add(state)
    return found


def title_matches(title: str, keywords: list[str]) -> bool:
    """Token-subset match so 'Hardware Design Engineer' still matches 'hardware engineer'."""
    tokens = set(normalized(title).split())
    if not tokens:
        return False
    return any(
        set(normalized(keyword).split()) <= tokens
        for keyword in keywords
        if normalized(keyword)
    )


def role_matches(job: Job, keywords: list[str]) -> bool:
    return title_matches(job.title, keywords)


def is_entry_level_title(title: str, entry_terms: list[str]) -> bool:
    tokens = set(normalized(title).split())
    return any(set(normalized(term).split()) <= tokens for term in entry_terms if normalized(term))


def seniority_terms_in_title(title: str, excluded_terms: list[str]) -> set[str]:
    """Seniority markers in a title, matched as whole tokens.

    Token matching matters: substring matching would find "ii" inside "IIoT" and
    "lead" inside "leadership".
    """
    tokens = set(normalized(title).split())
    return {term for term in excluded_terms if set(normalized(term).split()) <= tokens}


def title_is_plausible(title: str, config: dict) -> bool:
    """Can this title qualify at all, judged from the title alone?

    Collectors use this to avoid spending a request per posting on roles that
    the eligibility rules would discard anyway. It must stay consistent with
    ``evaluate``: keyword relevance and seniority are both title-only rules.
    """
    if not title_matches(title, config.get("search_keywords", [])):
        return False
    senior = seniority_terms_in_title(title, config.get("excluded_title_terms", []))
    return not senior or is_entry_level_title(title, config.get("entry_level_terms", []))


def mandatory_experience_years(text: str) -> int | None:
    matches = re.findall(r"(\d+)\+?\s*(?:-\s*\d+\s*)?years?(?:\s+of)?\s+(?:professional\s+)?experience", text.lower())
    return max(map(int, matches)) if matches else None


def evaluate(job: Job, config: dict, today: date) -> Job:
    job.state = job.state or extract_state(job.location)
    job.city = job.city or extract_city(job.location)
    job.arrangement = classify_arrangement(job)
    body = f"{job.title} {job.description}"
    age_limit = today - timedelta(days=int(config["maximum_job_age_days"]))
    strict = config.get("strict_publication_dates", True)

    if job.publication_date is None:
        job.cautions.append("Publication date is not confirmed")
        if strict:
            job.disqualified = True
    else:
        if not job.publication_date_confirmed:
            job.cautions.append(
                "Publication date is not confirmed; it was derived from a last-updated timestamp"
            )
            if strict:
                job.disqualified = True
        if not age_limit <= job.publication_date <= today + timedelta(days=1):
            job.disqualified = True
            job.cautions.append("Outside the configured publication-date window")

    if not role_matches(job, config.get("search_keywords", [])):
        job.disqualified = True
        job.cautions.append("Weak electronic/electrical engineering title alignment")

    entry_terms = config.get("entry_level_terms", [])
    senior = seniority_terms_in_title(job.title, config.get("excluded_title_terms", []))
    if senior and not is_entry_level_title(job.title, entry_terms):
        job.disqualified = True
        job.cautions.append(
            f"Title indicates a level above entry ({', '.join(sorted(senior))})"
        )

    # The brief excludes roles that are primarily software with no meaningful
    # electronics, embedded, hardware, controls, energy, or semiconductor content.
    if config.get("require_electronics_signal", True) and not electronics_signals(job):
        job.disqualified = True
        job.cautions.append(
            "No meaningful electronics, embedded, hardware, controls, or power content found"
        )

    # The candidate needs a US-based role, so a location must be positively
    # confirmed as US rather than merely "not on the excluded list".
    if config.get("require_us_location", True) and not in_united_states(job.location, job.state):
        job.disqualified = True
        job.cautions.append(f"Location is not confirmed to be in the United States: {job.location}")

    excluded = set(config.get("excluded_states", []))
    if job.state in excluded and job.arrangement != "remote":
        job.disqualified = True
        job.cautions.append("Excluded western-state location")
    elif job.arrangement == "remote" and required_residence_states(body) & excluded:
        job.disqualified = True
        job.cautions.append("Remote role requires residence in an excluded western state")

    for restriction, patterns in DISQUALIFYING.items():
        if any(re.search(pattern, body, re.I) for pattern in patterns):
            job.disqualified = True
            job.restrictions.append(restriction.title() + " restriction")

    years = mandatory_experience_years(body)
    explicitly_entry = any(term in body.lower() for term in entry_terms)
    if years is not None and years > 2 and not explicitly_entry:
        job.disqualified = True
        job.cautions.append(f"Requires at least {years} years of experience")

    return job
