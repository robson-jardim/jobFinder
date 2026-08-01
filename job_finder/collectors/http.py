from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any
from urllib import robotparser
from urllib.parse import urlsplit

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

LOGGER = logging.getLogger(__name__)
USER_AGENT = "ElectronicEngineeringJobFinder/1.0 (+local research tool)"


class RobotsDisallowed(RuntimeError):
    """Raised when a host's robots.txt forbids the requested path."""


class HttpError(RuntimeError):
    """A 4xx response. Deliberately not a RequestException, so it is not retried:
    a missing board or a bad token will not become available on a second attempt."""


class CachedResponse:
    """Minimal stand-in for ``requests.Response`` served from the on-disk cache."""

    def __init__(self, text: str, status_code: int = 200):
        self.text = text
        self.status_code = status_code

    def json(self) -> Any:
        return json.loads(self.text)


class HttpClient:
    """Polite HTTP client: robots-aware, rate limited, retried, and cached.

    ``robots_exempt`` exists for one documented case: downloading a holdings
    document that a fund publishes for investors. See the README's compliance
    note. Job boards are never fetched with it.
    """

    def __init__(
        self,
        timeout: int = 20,
        attempts: int = 3,
        cache_dir: str | Path | None = None,
        cache_ttl_seconds: int = 3600,
        delay_seconds: float = 1.0,
        respect_robots: bool = True,
        user_agent: str | None = None,
    ):
        self.user_agent = user_agent or USER_AGENT
        self.timeout = timeout
        self.delay_seconds = delay_seconds
        self.respect_robots = respect_robots
        self.cache_ttl_seconds = cache_ttl_seconds
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": self.user_agent, "Accept": "application/json,text/csv,*/*"}
        )
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}
        self._last_request: dict[str, float] = {}
        self._send = retry(
            stop=stop_after_attempt(attempts),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            retry=retry_if_exception_type(requests.RequestException),
            reraise=True,
        )(self._request)

    # ---------------------------------------------------------------- public

    def get(self, url: str, *, robots_exempt: bool = False) -> Any:
        return self._fetch("GET", url, None, robots_exempt)

    def post_json(self, url: str, payload: dict, *, robots_exempt: bool = False) -> Any:
        return self._fetch("POST", url, payload, robots_exempt)

    def robots_allows(self, url: str) -> bool:
        rules = self._robots_for(url)
        return True if rules is None else rules.can_fetch(self.user_agent, url)

    # --------------------------------------------------------------- internal

    def _fetch(self, method: str, url: str, payload: dict | None, robots_exempt: bool) -> Any:
        cached = self._read_cache(method, url, payload)
        if cached is not None:
            return cached
        if self.respect_robots and not robots_exempt and not self.robots_allows(url):
            raise RobotsDisallowed(f"robots.txt disallows {url}")
        self._wait_for_turn(url)
        response = self._send(method, url, payload)
        self._write_cache(method, url, payload, response.text)
        return response

    def _request(self, method: str, url: str, payload: dict | None) -> requests.Response:
        if method == "POST":
            response = self.session.post(url, json=payload, timeout=self.timeout)
        else:
            response = self.session.get(url, timeout=self.timeout)
        if response.status_code >= 500:
            response.raise_for_status()  # transient: worth a retry
        if response.status_code >= 400:
            raise HttpError(f"HTTP {response.status_code} for {url}")
        return response

    def _wait_for_turn(self, url: str) -> None:
        """Honour our own delay floor and any Crawl-delay the host publishes."""
        host = urlsplit(url).netloc
        rules = self._robots_for(url)
        delay = self.delay_seconds
        if rules is not None:
            published = rules.crawl_delay(self.user_agent)
            if published:
                delay = max(delay, float(published))
        elapsed = time.monotonic() - self._last_request.get(host, 0.0)
        if self._last_request.get(host) and elapsed < delay:
            time.sleep(delay - elapsed)
        self._last_request[host] = time.monotonic()

    def _robots_for(self, url: str) -> robotparser.RobotFileParser | None:
        """Parsed rules for the host, or None when the host publishes none.

        robots.txt is fetched through this client's own session so the host sees
        the same User-Agent it will see for real requests. ``RobotFileParser.read()``
        is deliberately not used: it issues its own urllib request, and hosts that
        reject that agent (the SEC, for one) return 403, which the parser then
        interprets as "deny everything".

        A missing robots.txt means no rules, which is the conventional reading.
        A 401 or 403 on robots.txt itself is treated as a full disallow, per the
        robots specification.
        """
        parts = urlsplit(url)
        host = parts.netloc
        if host in self._robots:
            return self._robots[host]
        rules: robotparser.RobotFileParser | None = robotparser.RobotFileParser()
        robots_url = f"{parts.scheme}://{host}/robots.txt"
        try:
            response = self.session.get(robots_url, timeout=self.timeout)
            if response.status_code in (401, 403):
                LOGGER.warning("robots.txt for %s returned %s; treating as disallow all", host, response.status_code)
                rules.disallow_all = True
            elif response.status_code >= 400:
                rules = None
            else:
                rules.parse(response.text.splitlines())
        except Exception as exc:
            LOGGER.warning("Could not read robots.txt for %s (%s); proceeding", host, exc)
            rules = None
        self._robots[host] = rules
        return rules

    def _cache_path(self, method: str, url: str, payload: dict | None) -> Path | None:
        if not self.cache_dir:
            return None
        key = hashlib.sha256(
            f"{method}|{url}|{json.dumps(payload, sort_keys=True)}".encode()
        ).hexdigest()
        return self.cache_dir / f"{key}.json"

    def _read_cache(self, method: str, url: str, payload: dict | None) -> CachedResponse | None:
        path = self._cache_path(method, url, payload)
        if not path or not path.exists():
            return None
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None
        if time.time() - entry.get("stored", 0) > self.cache_ttl_seconds:
            return None
        LOGGER.debug("Cache hit for %s", url)
        return CachedResponse(entry["text"])

    def _write_cache(self, method: str, url: str, payload: dict | None, text: str) -> None:
        path = self._cache_path(method, url, payload)
        if not path:
            return
        try:
            path.write_text(
                json.dumps({"stored": time.time(), "url": url, "text": text}),
                encoding="utf-8",
            )
        except OSError as exc:  # a cache failure must never break a run
            LOGGER.warning("Could not write cache entry for %s: %s", url, exc)
