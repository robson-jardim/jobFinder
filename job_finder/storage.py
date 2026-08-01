from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

from job_finder.models import Job
from job_finder.normalization import normalized

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    unique_id TEXT PRIMARY KEY,
    requisition_id TEXT,
    company TEXT NOT NULL,
    position TEXT NOT NULL,
    location TEXT,
    job_url TEXT,
    canonical_url TEXT,
    publication_date TEXT,
    first_detected TEXT NOT NULL,
    last_verified TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    salary_json TEXT,
    sponsorship_language TEXT,
    match_score REAL,
    content_hash TEXT,
    source TEXT,
    etf_membership TEXT,
    snapshot_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_company_req ON jobs(company, requisition_id);
CREATE INDEX IF NOT EXISTS idx_jobs_active ON jobs(active);
CREATE INDEX IF NOT EXISTS idx_jobs_hash ON jobs(content_hash);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date TEXT NOT NULL,
    completed_at TEXT,
    jobs_reviewed INTEGER DEFAULT 0,
    qualifying_jobs INTEGER DEFAULT 0
);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    def upsert(self, jobs: list[Job], today: date) -> tuple[list[Job], list[dict]]:
        seen_ids = {job.unique_id for job in jobs}
        with self.connect() as connection:
            # Every row, not only the active ones: a posting that disappeared for
            # a run and came back is not a new requisition.
            previous = {
                row["unique_id"]: row
                for row in connection.execute("SELECT * FROM jobs").fetchall()
            }
            still_active = {
                unique_id for unique_id, row in previous.items() if row["active"]
            }
            for job in jobs:
                old = previous.get(job.unique_id)
                job.is_new = old is None
                if old is None:
                    job.change_status = "new"
                else:
                    job.first_detected = date.fromisoformat(old["first_detected"])
                    if not old["active"]:
                        job.change_status = "relisted"
                    elif old["content_hash"] != job.content_hash:
                        job.change_status = "changed"
                    else:
                        job.change_status = "still open"
                payload = job.to_dict()
                connection.execute(
                    """
                    INSERT INTO jobs (
                        unique_id,requisition_id,company,position,location,job_url,
                        canonical_url,publication_date,first_detected,last_verified,active,
                        salary_json,sponsorship_language,match_score,content_hash,source,
                        etf_membership,snapshot_json
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(unique_id) DO UPDATE SET
                        position=excluded.position,location=excluded.location,
                        job_url=excluded.job_url,canonical_url=excluded.canonical_url,
                        publication_date=excluded.publication_date,
                        last_verified=excluded.last_verified,active=1,
                        salary_json=excluded.salary_json,
                        sponsorship_language=excluded.sponsorship_language,
                        match_score=excluded.match_score,content_hash=excluded.content_hash,
                        source=excluded.source,etf_membership=excluded.etf_membership,
                        snapshot_json=excluded.snapshot_json
                    """,
                    (
                        job.unique_id, job.requisition_id, job.company, job.title,
                        job.location, job.url, job.url,
                        job.publication_date.isoformat() if job.publication_date else None,
                        (job.first_detected or today).isoformat(), today.isoformat(), 1,
                        json.dumps(payload["salary"]), job.sponsorship, job.score,
                        job.content_hash, job.source, json.dumps(job.etfs), json.dumps(payload),
                    ),
                )
            removed = []
            for unique_id in still_active:
                row = previous[unique_id]
                if unique_id not in seen_ids:
                    connection.execute(
                        "UPDATE jobs SET active=0,last_verified=? WHERE unique_id=?",
                        (today.isoformat(), unique_id),
                    )
                    removed.append(dict(row))
        return jobs, removed

    def all_active(self) -> list[dict]:
        with self.connect() as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM jobs WHERE active=1")]

    def snapshots(self, active_only: bool = True) -> list[dict]:
        """Stored job snapshots, for rendering a report without re-collecting."""
        query = "SELECT snapshot_json FROM jobs" + (" WHERE active=1" if active_only else "")
        with self.connect() as connection:
            return [json.loads(row["snapshot_json"]) for row in connection.execute(query)]

    def history_keys(self) -> dict[str, dict]:
        """Map a company/title/location signature to the earliest record seen.

        Used to recognise a repost: the same opening re-listed under a new URL,
        which would otherwise look like a brand-new requisition.
        """
        history: dict[str, dict] = {}
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT unique_id, company, position, location, first_detected FROM jobs"
            ).fetchall()
        for row in rows:
            key = repost_key(row["company"], row["position"], row["location"] or "")
            current = history.get(key)
            if current is None or row["first_detected"] < current["first_detected"]:
                history[key] = dict(row)
        return history

    def salary_observations(self) -> list[dict]:
        """Employer-published ranges already collected, for salary estimation."""
        from job_finder.research.salary import role_family

        rows: list[dict] = []
        with self.connect() as connection:
            for row in connection.execute(
                "SELECT position, salary_json, snapshot_json FROM jobs WHERE salary_json IS NOT NULL"
            ):
                try:
                    salary = json.loads(row["salary_json"])
                    snapshot = json.loads(row["snapshot_json"])
                except (ValueError, TypeError):
                    continue
                if not salary.get("employer_published") or salary.get("minimum") is None:
                    continue
                rows.append(
                    {
                        "family": role_family(row["position"]),
                        "state": snapshot.get("state", ""),
                        "period": salary.get("period", "year"),
                        "minimum": salary["minimum"],
                        "maximum": salary.get("maximum") or salary["minimum"],
                    }
                )
        return rows

    def record_run(self, run_date: date, jobs_reviewed: int, qualifying_jobs: int) -> None:
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO runs (run_date, completed_at, jobs_reviewed, qualifying_jobs)"
                " VALUES (?,?,?,?)",
                (run_date.isoformat(), datetime.now().astimezone().isoformat(),
                 jobs_reviewed, qualifying_jobs),
            )


def repost_key(company: str, title: str, location: str) -> str:
    return "|".join(normalized(part) for part in (company, title, location))

