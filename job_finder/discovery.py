from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

import yaml

from job_finder.collectors.etf_holdings import collect_holdings
from job_finder.collectors.http import HttpClient
from job_finder.research import sec

LOGGER = logging.getLogger(__name__)

GREENHOUSE_BOARD = "https://boards-api.greenhouse.io/v1/boards/{token}"
GREENHOUSE_PROBE = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
LEVER_PROBE = "https://api.lever.co/v0/postings/{token}?mode=json&limit=1"

# Two different strips, because they answer two different questions.
#
# CORPORATE_SUFFIXES is for *comparing* names, where descriptive words are noise:
# "Kodiak" and "Kodiak AI, Inc." are plausibly the same company.
CORPORATE_SUFFIXES = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|plc|ltd|limited|holdings?|"
    r"group|the|class|cl|a|b|technologies|technology|systems|international|"
    r"industries|nv|sa|ag|se)\b",
    re.I,
)

# LEGAL_FORMS is for *building* slugs and tenants, where descriptive words are
# part of the identity. Stripping "International" and "Group" turned
# "American International Group" into "american", which is a real but entirely
# unrelated Workday tenant.
LEGAL_FORMS = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|plc|ltd|limited|llc|lp|llp|"
    r"holdings?|the|class|cl|nv|sa|ag|se)\b\.?",
    re.I,
)

# A single generic word is not an identity. Each of these resolves to some
# company's real board, just not the one being searched for.
GENERIC_SLUGS = frozenset({
    "american", "national", "united", "general", "first", "new", "standard",
    "global", "pacific", "atlantic", "continental", "allied", "premier",
    "universal", "international", "southern", "northern", "eastern", "western",
    "central", "air", "space", "range", "noble", "summit", "liberty", "capital",
    "enterprise", "advance", "public", "service", "energy", "power", "digital",
})


def slug_words(company: str) -> list[str]:
    """Identity-bearing words of a company name, in order."""
    return [word for word in re.split(r"[^a-z0-9]+", LEGAL_FORMS.sub(" ", (company or "").lower())) if word]


def distinctive(slug: str, words: list[str]) -> bool:
    """Reject a slug that carries no identity of its own.

    Two ways that happens, both observed against live boards:
    a single generic word ("american" is a real tenant, but not AIG's), and an
    initialism ("ch" from "C. H. Robinson" is Honda Canada's tenant). A short
    slug is only rejected when it came from initials, because genuine short
    tenants exist — KLA's really is "kla".
    """
    if not slug or slug in GENERIC_SLUGS:
        return False
    contributors = [word for word in words if word and word in slug]
    if len(slug) <= 3 and (len(contributors) > 1 or any(len(w) == 1 for w in contributors)):
        return False
    return True


@dataclass
class Candidate:
    ticker: str
    company: str
    etfs: list[str] = field(default_factory=list)
    headquarters: str = "Not confirmed"
    us_headquartered: bool = False
    industry: str = "Not confirmed"
    ats: str = ""
    board_token: str = ""
    board_name: str = ""
    tenant: str = ""
    site: str = ""
    host: str = ""
    verified: bool = False
    note: str = ""

    def to_source(self) -> dict:
        source = {
            "company": self.company,
            "ticker": self.ticker,
            "headquarters": self.headquarters,
            "us_headquartered": self.us_headquartered,
            "industry": self.industry,
            "etfs": self.etfs,
            # Only a board whose own declared name matches the registrant is
            # enabled automatically. Everything else waits for a human.
            "enabled": bool(self.ats) and self.verified,
            "everify": "unknown",
            "sponsorship_history": "unknown",
        }
        if self.ats == "workday":
            source["ats"] = "workday"
            source["tenant"] = self.tenant
            source["site"] = self.site
            source["host"] = self.host
            source["search_text"] = "engineer"
        elif self.ats:
            source["ats"] = self.ats
            source["board_token"] = self.board_token
        if self.ats and not self.verified:
            source["confirm_before_enabling"] = self.note or "Board identity unverified"
        return source


def name_tokens(name: str) -> set[str]:
    base = CORPORATE_SUFFIXES.sub(" ", (name or "").lower())
    return {word for word in re.split(r"[^a-z0-9]+", base) if word}


def names_match(board_name: str, company: str) -> bool:
    """Does a board's own declared name identify this registrant?

    The shorter token set must be contained in the longer one *and* account for
    at least half of it. Containment alone is too weak: "Super Technologies"
    reduces to {super}, which is a subset of {super, micro, computer}, so
    Super Micro Computer matched a gaming company's board. Requiring half the
    identity keeps "Kodiak" ≈ "Kodiak AI" while rejecting that.
    """
    board, registrant = name_tokens(board_name), name_tokens(company)
    if not board or not registrant:
        return False
    shorter, longer = sorted((board, registrant), key=len)
    return shorter <= longer and len(shorter) * 2 >= len(longer)


def board_slugs(company: str) -> list[str]:
    """Plausible Greenhouse/Lever board identifiers for a registrant name."""
    ordered = slug_words(company)
    if not ordered:
        return []
    candidates = ["".join(ordered), ordered[0]]
    if len(ordered) > 1:
        candidates.append("".join(ordered[:2]))
        candidates.append("-".join(ordered))
    seen: list[str] = []
    for item in candidates:
        if len(item) > 2 and item not in seen and distinctive(item, ordered):
            seen.append(item)
    return seen


WORKDAY_ROBOTS = "https://{tenant}.{host}.myworkdayjobs.com/robots.txt"
WORKDAY_JOBS = "https://{tenant}.{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
WORKDAY_HOSTS = ("wd1", "wd5", "wd3")
SITEMAP = re.compile(r"^Sitemap:\s*https://[^/]+/([^/\s]+)", re.I | re.M)
# A careers site whose name says early careers is the most useful one here.
EARLY_CAREER_HINT = re.compile(r"early|campus|university|graduate|student", re.I)


def probe_workday(company: str, client: HttpClient) -> tuple[str, str, str] | None:
    """Find a company's Workday tenant and careers site, or None.

    The tenant is a subdomain the company itself owns, so a tenant slug matching
    the registrant name is strong identity evidence. Site names are read from the
    tenant's own robots.txt, which publishes them as Sitemap directives — the
    file whose entire purpose is telling automated clients what exists.
    """
    words = slug_words(company)
    if not words:
        return None
    tenants = ["".join(words)] + (["".join(words[:2])] if len(words) > 1 else [])
    tenants = [t for t in dict.fromkeys(tenants) if distinctive(t, words)]
    for tenant in tenants:
        for host in WORKDAY_HOSTS:
            try:
                robots = client.get(WORKDAY_ROBOTS.format(tenant=tenant, host=host)).text
            except Exception:
                continue
            sites = list(dict.fromkeys(SITEMAP.findall(robots)))
            if not sites:
                continue
            # Prefer an early-careers site when the tenant publishes one.
            sites.sort(key=lambda name: (not EARLY_CAREER_HINT.search(name), len(name)))
            for site in sites:
                try:
                    payload = client.post_json(
                        WORKDAY_JOBS.format(tenant=tenant, host=host, site=site),
                        {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""},
                    ).json()
                except Exception:
                    continue
                if payload.get("jobPostings"):
                    LOGGER.info("%s: found workday tenant '%s' site '%s'", company, tenant, site)
                    return tenant, site, host
    return None


def probe_board(company: str, client: HttpClient) -> tuple[str, str, str, bool]:
    """Find a live public board, returning (ats, token, board_name, verified).

    Only the boards' own documented JSON APIs are called; nothing is scraped.
    A board counts only when it returns postings, and it is *verified* only when
    the board itself declares a name matching the registrant. A bare first-word
    slug like "archer" resolves to some other company's board far more often
    than not, so an unverified hit is reported for review rather than enabled.
    """
    for token in board_slugs(company):
        for ats, url in (("greenhouse", GREENHOUSE_PROBE), ("lever", LEVER_PROBE)):
            try:
                payload = client.get(url.format(token=token)).json()
            except Exception:
                continue
            postings = payload.get("jobs") if isinstance(payload, dict) else payload
            if not postings:
                continue
            board_name, verified = _identify(ats, token, company, postings, client)
            LOGGER.info(
                "%s: found %s board '%s' (%s)",
                company, ats, token, "verified" if verified else f"UNVERIFIED, board says '{board_name}'",
            )
            return ats, token, board_name, verified
    return "", "", "", False


def _identify(ats: str, token: str, company: str, postings, client: HttpClient) -> tuple[str, bool]:
    """Ask the board who it belongs to, and compare with the registrant."""
    board_name = ""
    if ats == "greenhouse":
        try:
            board_name = (client.get(GREENHOUSE_BOARD.format(token=token)).json() or {}).get("name", "")
        except Exception:
            board_name = ""
        if not board_name and isinstance(postings, list) and postings:
            board_name = str(postings[0].get("company_name") or "")
        return board_name, names_match(board_name, company)
    # Lever exposes no board-name endpoint, so the slug itself must be a strong
    # match: the full name or its first two words, never a bare first word.
    words = slug_words(company)
    strong = {"".join(words), "-".join(words)} | ({"".join(words[:2])} if len(words) > 1 else set())
    return "", token in strong and distinctive(token, words)


def discover(
    symbols: list[str],
    client: HttpClient,
    config: dict | None = None,
    limit: int | None = None,
    probe: bool = True,
    known_tickers: set[str] | None = None,
) -> tuple[list[Candidate], list[str]]:
    """Resolve ETF holdings into candidate ``company_sources`` entries.

    ``known_tickers`` are skipped outright. Adding an ETF to an existing config
    should only cost the lookups for companies that are genuinely new.
    """
    holdings, errors = collect_holdings(symbols, client, config)
    if not holdings:
        return [], errors

    known = {item.upper() for item in (known_tickers or set())}
    membership: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for holding in holdings:
        ticker = holding.ticker.upper()
        if ticker in known:
            continue
        membership.setdefault(ticker, []).append(holding.etf)
        names.setdefault(ticker, holding.company)
    if known:
        LOGGER.info("Skipping %d tickers already in the configuration", len(known))

    sec_client = sec.client_for(config, client)
    try:
        index = sec.ticker_map(sec_client)
    except Exception as exc:
        errors.append(f"SEC ticker index unavailable ({exc}); headquarters unverified")
        index = {}

    candidates: list[Candidate] = []
    for ticker in sorted(membership)[: limit or len(membership)]:
        candidate = Candidate(
            ticker=ticker,
            company=names[ticker].title(),
            etfs=sorted(set(membership[ticker])),
        )
        if index:
            try:
                found = sec.profile(ticker, sec_client, index)
                if found.cik:
                    candidate.company = found.name.title()
                    candidate.headquarters = found.headquarters
                    candidate.us_headquartered = found.us_headquartered
                    candidate.industry = found.industry
                else:
                    candidate.note = "No SEC registrant matched this ticker"
            except Exception as exc:
                candidate.note = f"SEC lookup failed ({exc})"
        if not candidate.us_headquartered:
            candidate.note = candidate.note or "Headquarters is outside the United States"
            candidates.append(candidate)
            continue
        if probe:
            (
                candidate.ats,
                candidate.board_token,
                candidate.board_name,
                candidate.verified,
            ) = probe_board(candidate.company, client)
            if not candidate.verified:
                # Greenhouse and Lever skew heavily to software companies. The
                # established electronics and industrial employers are on Workday.
                found = probe_workday(candidate.company, client)
                if found:
                    candidate.tenant, candidate.site, candidate.host = found
                    candidate.ats, candidate.board_token = "workday", ""
                    candidate.verified = True
                    candidate.note = ""
            if not candidate.ats:
                candidate.note = "No public Greenhouse, Lever, or Workday careers site found"
            elif not candidate.verified:
                candidate.note = (
                    f"Board '{candidate.board_token}' does not confirm it belongs to this "
                    f"company" + (f" (it calls itself '{candidate.board_name}')" if candidate.board_name else "")
                )
        candidates.append(candidate)
    return flag_ambiguous_tokens(candidates), errors


def flag_ambiguous_tokens(candidates: list[Candidate]) -> list[Candidate]:
    """A slug claimed by two registrants identifies neither of them."""
    counts: dict[tuple[str, str], int] = {}
    for item in candidates:
        if item.board_token:
            key = (item.ats, item.board_token)
            counts[key] = counts.get(key, 0) + 1
    for item in candidates:
        if item.board_token and counts[(item.ats, item.board_token)] > 1:
            item.verified = False
            item.note = (
                f"Board '{item.board_token}' was matched by more than one company, so it "
                "cannot identify either. Confirm the correct owner before enabling."
            )
            LOGGER.warning("%s: ambiguous board token '%s'", item.company, item.board_token)
    return candidates


def as_yaml(candidates: list[Candidate]) -> str:
    usable = [item.to_source() for item in candidates if item.us_headquartered]
    return yaml.safe_dump({"company_sources": usable}, sort_keys=False, allow_unicode=True)


def summarize(candidates: list[Candidate]) -> dict[str, list[Candidate]]:
    return {
        "verified": [c for c in candidates if c.us_headquartered and c.ats and c.verified],
        "unverified": [c for c in candidates if c.us_headquartered and c.ats and not c.verified],
        "no_board": [c for c in candidates if c.us_headquartered and not c.ats],
        "foreign": [c for c in candidates if not c.us_headquartered],
    }


def audit_sources(sources: list[dict]) -> list[tuple[dict, str]]:
    """Re-check already-written entries against the current identity rules.

    Returns the entries that should not be enabled, with the reason. Lets a
    tightened rule be applied to an existing config without re-probing every
    board over the network.
    """
    problems: list[tuple[dict, str]] = []
    for source in sources:
        slug = str(source.get("tenant") or source.get("board_token") or "")
        if not slug:
            continue
        words = slug_words(str(source.get("company", "")))
        if not distinctive(slug, words):
            problems.append((
                source,
                f"'{slug}' is a generic word or an initialism, so it cannot identify "
                f"{source.get('company')}",
            ))
    return problems


def merge_into_config(path, candidates: list[Candidate]) -> int:
    """Add newly discovered companies to config.yaml without touching existing ones."""
    from pathlib import Path

    config_path = Path(path)
    document = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    existing = document.get("company_sources") or []
    known = {str(item.get("ticker", "")).upper() for item in existing}
    added = [
        item.to_source()
        for item in candidates
        if item.us_headquartered and item.ticker.upper() not in known
    ]
    if not added:
        return 0
    document["company_sources"] = existing + added
    config_path.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return len(added)
