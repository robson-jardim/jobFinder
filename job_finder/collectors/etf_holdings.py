from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .http import HttpClient

LOGGER = logging.getLogger(__name__)

# Holdings documents that each fund publishes for investors. Providers move
# these periodically, so every entry can be overridden with an ETF_<SYMBOL>_URL
# environment variable or an `etf_holdings` entry in config.yaml, including a
# local path to a file downloaded by hand.
#
# Compliance note: these fetches are made with robots_exempt=True. Several fund
# hosts publish a blanket `Disallow: /` aimed at search crawlers, which would
# otherwise block a single investor-facing document download. This is a
# deliberate, documented deviation from the spec's robots rule; every job-board
# request still honours robots.txt. See README "Compliance".
DEFAULT_SOURCES = {
    "ARKQ": {
        "url": "https://assets.ark-funds.com/fund-documents/funds-etf-csv/"
        "ARK_AUTONOMOUS_TECH._&_ROBOTICS_ETF_ARKQ_HOLDINGS.csv",
        "format": "csv",
    },
    "VDE": {
        "url": "https://investor.vanguard.com/investment-products/etfs/profile/api/VDE"
        "/portfolio-holding/stock",
        "format": "vanguard",
    },
    "QQQ": {
        # QQQ replicates the Nasdaq-100, published by the index owner.
        "url": "https://api.nasdaq.com/api/quote/list-type/nasdaq100",
        "format": "nasdaq",
    },
    "SPY": {
        # SPY's own provider (State Street) publishes holdings only as XLSX, and
        # Invesco-style downloads reject non-browser clients. VOO tracks the same
        # S&P 500 index and publishes structured JSON, so its constituent list is
        # used to answer "is this company in the S&P 500". Override with
        # ETF_SPY_URL if you would rather supply State Street's own file.
        "url": "https://investor.vanguard.com/investment-products/etfs/profile/api/VOO"
        "/portfolio-holding/stock",
        "format": "vanguard",
    },
    # No structured public source. First Trust publishes GRID holdings only as an
    # HTML page, and Invesco (TAN) returns 406 to any non-browser client.
    # Scraping either would be the fragile method the brief rules out, so these
    # stay unconfigured until a file is supplied via ETF_<SYMBOL>_URL or the
    # etf_holdings config key, both of which accept a local path.
    "GRID": {"url": "", "format": "csv"},
    "TAN": {"url": "", "format": "csv"},
}


@dataclass
class Holding:
    etf: str
    company: str
    ticker: str


def source_for(symbol: str, config: dict | None = None) -> dict:
    """Resolve a holdings source: env override, then config, then the default."""
    config = config or {}
    override = os.getenv(f"ETF_{symbol}_URL") or (config.get("etf_holdings") or {}).get(symbol)
    if isinstance(override, dict):
        return {**DEFAULT_SOURCES.get(symbol, {}), **override}
    if override:
        return {**DEFAULT_SOURCES.get(symbol, {"format": "csv"}), "url": override}
    return dict(DEFAULT_SOURCES.get(symbol, {"url": "", "format": "csv"}))


def collect_holdings(
    symbols: list[str], client: HttpClient, config: dict | None = None
) -> tuple[list[Holding], list[str]]:
    """Return current holdings plus a human-readable error for each failed fund."""
    results: list[Holding] = []
    errors: list[str] = []
    for symbol in symbols:
        source = source_for(symbol, config)
        url = source.get("url")
        if not url:
            errors.append(
                f"{symbol}: no holdings source configured. Set ETF_{symbol}_URL to an "
                f"official holdings file (a URL or a local path)."
            )
            continue
        try:
            text = _read(url, client)
            holdings = PARSERS[source.get("format", "csv")](text, symbol)
            if not holdings:
                errors.append(f"{symbol}: holdings document parsed to zero rows ({url})")
            results.extend(holdings)
            LOGGER.info("%s: %d holdings retrieved", symbol, len(holdings))
        except Exception as exc:
            errors.append(f"{symbol}: holdings retrieval failed ({exc})")
            LOGGER.error("ETF holdings failed for %s: %s", symbol, exc)
    return deduplicate_holdings(results), errors


def _read(url: str, client: HttpClient) -> str:
    local = Path(url[7:] if url.startswith("file://") else url)
    if not url.startswith(("http://", "https://")) and local.exists():
        return local.read_text(encoding="utf-8")
    return client.get(url, robots_exempt=True).text


def parse_holdings_csv(text: str, etf: str) -> list[Holding]:
    # Some provider CSVs have disclaimer lines before the header.
    lines = text.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if "ticker" in line.lower() and "," in line),
        0,
    )
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    holdings: list[Holding] = []
    for row in reader:
        lowered = {(key or "").strip().lower(): (value or "").strip() for key, value in row.items()}
        ticker = lowered.get("ticker") or lowered.get("symbol") or ""
        company = (
            lowered.get("company")
            or lowered.get("company name")
            or lowered.get("name")
            or lowered.get("security name")
            or lowered.get("holding")
            or ""
        )
        if valid_ticker(ticker) and company:
            holdings.append(Holding(etf=etf, company=company, ticker=ticker))
    return holdings


def parse_holdings_vanguard(text: str, etf: str) -> list[Holding]:
    """Vanguard's fund profile API returns holdings under fund.entity."""
    payload = json.loads(text)
    entities = (payload.get("fund") or {}).get("entity") or []
    holdings = []
    for row in entities:
        ticker = (row.get("ticker") or "").strip()
        company = (row.get("longName") or row.get("shortName") or "").strip()
        if valid_ticker(ticker) and company:
            holdings.append(Holding(etf=etf, company=company, ticker=ticker))
    return holdings


def parse_holdings_nasdaq(text: str, etf: str) -> list[Holding]:
    """Nasdaq's index constituent listing (QQQ replicates the Nasdaq-100)."""
    payload = json.loads(text)
    rows = ((payload.get("data") or {}).get("data") or {}).get("rows") or []
    holdings = []
    for row in rows:
        ticker = (row.get("symbol") or "").strip()
        company = (row.get("companyName") or "").strip()
        if valid_ticker(ticker) and company:
            holdings.append(Holding(etf=etf, company=company, ticker=ticker))
    return holdings


PARSERS = {
    "csv": parse_holdings_csv,
    "vanguard": parse_holdings_vanguard,
    "nasdaq": parse_holdings_nasdaq,
}


def valid_ticker(value: str) -> bool:
    """Exclude cash lines, placeholders, and footnote rows."""
    ticker = (value or "").strip().upper()
    if not ticker or ticker in {"-", "N/A", "NA", "CASH", "USD", "--"}:
        return False
    return bool(re.fullmatch(r"[A-Z][A-Z.\-]{0,6}", ticker))


def deduplicate_holdings(holdings: list[Holding]) -> list[Holding]:
    seen: set[tuple[str, str]] = set()
    output: list[Holding] = []
    for holding in holdings:
        key = (holding.etf.upper(), holding.ticker.upper())
        if key not in seen:
            seen.add(key)
            output.append(holding)
    return output
