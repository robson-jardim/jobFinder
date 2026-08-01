from __future__ import annotations

import csv
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

LOGGER = logging.getLogger(__name__)

# USCIS and DOL publish these as very large spreadsheets that would be wasteful
# to download on every scheduled run, and their file names change each quarter.
# They are therefore read from local copies the operator supplies. See the
# README for where to download them. Absent files simply mean "Unknown"; nothing
# here guesses an employer's sponsorship posture.
LEGAL_SUFFIXES = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|llc|lp|llp|plc|ltd|limited|"
    r"holdings?|group|usa|us|na|the)\b\.?",
    re.I,
)


@dataclass
class SponsorshipEvidence:
    everify: str = "unknown"
    h1b_filings: int = 0
    matched_name: str = ""
    sources: list[str] = field(default_factory=list)

    @property
    def history(self) -> str:
        """Coarse sponsorship history used by the classifier."""
        if self.h1b_filings >= 25:
            return "high"
        if self.h1b_filings >= 3:
            return "moderate"
        if self.h1b_filings > 0:
            return "some"
        return "unknown"

    def describe(self) -> str:
        if not self.sources:
            return "Unknown: no E-Verify or H-1B disclosure dataset is configured."
        parts = []
        if self.everify == "yes":
            parts.append("Listed as an E-Verify participating employer")
        elif self.everify == "no":
            parts.append("Not found in the E-Verify participating-employer list")
        if self.h1b_filings:
            parts.append(f"{self.h1b_filings} H-1B labour condition application(s) on record")
        else:
            parts.append("No H-1B labour condition applications matched")
        return (
            "; ".join(parts)
            + ". Evidence of past practice only, not a commitment to sponsor this role."
        )


def canonical_employer(name: str) -> str:
    """Normalise an employer name so datasets and registrants can be compared."""
    stripped = LEGAL_SUFFIXES.sub(" ", (name or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


@lru_cache(maxsize=8)
def _load_column(path: str, name_column: str, value_column: str | None) -> tuple:
    """Read an operator-supplied CSV into (name -> value) pairs."""
    rows: list[tuple[str, str]] = []
    file_path = Path(path)
    if not file_path.exists():
        LOGGER.warning("Sponsorship dataset not found: %s", path)
        return tuple()
    with file_path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            lowered = {(key or "").strip().lower(): (value or "").strip() for key, value in row.items()}
            employer = lowered.get(name_column.lower(), "")
            if not employer:
                continue
            rows.append((canonical_employer(employer), lowered.get((value_column or "").lower(), "")))
    LOGGER.info("Loaded %d rows from %s", len(rows), path)
    return tuple(rows)


def evidence_for(company_name: str, config: dict | None = None) -> SponsorshipEvidence:
    """Look an employer up in the configured E-Verify and H-1B datasets."""
    settings = (config or {}).get("sponsorship_data") or {}
    target = canonical_employer(company_name)
    result = SponsorshipEvidence()
    if not target:
        return result

    everify_path = settings.get("everify_csv")
    if everify_path:
        rows = _load_column(
            everify_path, settings.get("everify_name_column", "employer name"), None
        )
        if rows:
            result.sources.append(str(everify_path))
            match = next((name for name, _ in rows if name == target), "")
            result.everify = "yes" if match else "no"
            result.matched_name = match

    h1b_path = settings.get("h1b_csv")
    if h1b_path:
        rows = _load_column(
            h1b_path, settings.get("h1b_name_column", "employer_name"), None
        )
        if rows:
            result.sources.append(str(h1b_path))
            result.h1b_filings = sum(1 for name, _ in rows if name == target)
    return result
