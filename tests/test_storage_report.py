from datetime import date, datetime, timedelta

from job_finder.models import Company, Job, RunStats, Salary
from job_finder.reporting import render_report
from job_finder.storage import Database


def job(content="hash", **overrides):
    values = dict(
        unique_id="job-1", company="Acme", title="Electronics Engineer I",
        location="Austin, TX", state="TX", url="https://example.com/1",
        source="test", publication_date=date.today(), publication_date_confirmed=True,
        first_detected=date.today(), last_verified=date.today(), content_hash=content,
        etfs=["QQQ"], score=80,
    )
    values.update(overrides)
    return Job(**values)


def test_database_detects_new_changed_and_removed(tmp_path):
    database = Database(tmp_path / "jobs.sqlite3")
    jobs, removed = database.upsert([job()], date.today())
    assert jobs[0].change_status == "new"
    jobs, _ = database.upsert([job("changed")], date.today())
    assert jobs[0].change_status == "changed"
    _, removed = database.upsert([], date.today())
    assert removed[0]["unique_id"] == "job-1"


def test_unchanged_job_is_not_reported_as_new(tmp_path):
    database = Database(tmp_path / "jobs.sqlite3")
    database.upsert([job()], date.today())
    jobs, _ = database.upsert([job()], date.today())
    assert jobs[0].is_new is False
    assert jobs[0].change_status == "still open"


def test_a_job_that_disappears_and_returns_is_not_new(tmp_path):
    """Only rows that were active count as removed, and history survives removal."""
    database = Database(tmp_path / "jobs.sqlite3")
    first_seen = date.today() - timedelta(days=20)
    database.upsert([job(first_detected=first_seen)], first_seen)
    database.upsert([], date.today())            # vanished for one run
    jobs, removed = database.upsert([job()], date.today())   # and came back
    assert jobs[0].is_new is False
    assert jobs[0].change_status == "relisted"
    assert jobs[0].first_detected == first_seen
    # The already-inactive row must not be reported as removed a second time.
    assert removed == []


def test_history_keys_expose_the_earliest_sighting(tmp_path):
    database = Database(tmp_path / "jobs.sqlite3")
    early = date.today() - timedelta(days=40)
    database.upsert([job(unique_id="old", first_detected=early)], early)
    keys = database.history_keys()
    assert len(keys) == 1
    assert list(keys.values())[0]["first_detected"] == early.isoformat()


def test_salary_observations_only_include_employer_published_ranges(tmp_path):
    database = Database(tmp_path / "jobs.sqlite3")
    database.upsert(
        [
            job(unique_id="a", salary=Salary(80000, 100000, employer_published=True)),
            job(unique_id="b", salary=Salary(70000, 90000, employer_published=False)),
            job(unique_id="c"),
        ],
        date.today(),
    )
    observations = database.salary_observations()
    assert len(observations) == 1
    assert observations[0]["minimum"] == 80000
    assert observations[0]["state"] == "TX"


def test_runs_table_records_each_execution(tmp_path):
    database = Database(tmp_path / "jobs.sqlite3")
    database.record_run(date.today(), jobs_reviewed=12, qualifying_jobs=3)
    with database.connect() as connection:
        rows = connection.execute("SELECT * FROM runs").fetchall()
    assert len(rows) == 1 and rows[0]["qualifying_jobs"] == 3


def test_snapshots_round_trip_into_job_objects(tmp_path):
    database = Database(tmp_path / "jobs.sqlite3")
    original = job(salary=Salary(80000, 90000, employer_published=True))
    database.upsert([original], date.today())
    restored = [Job.from_dict(item) for item in database.snapshots()]
    assert len(restored) == 1
    assert restored[0].title == original.title
    assert restored[0].publication_date == original.publication_date
    assert restored[0].salary.minimum == 80000
    assert restored[0].salary.display == original.salary.display


def test_html_generation_escapes_content_and_contains_filters(tmp_path):
    item = job()
    item.title = "<script>alert(1)</script>"
    stats = RunStats(datetime.now().astimezone(), qualifying_jobs=1)
    output = render_report([item], {"Acme": Company(name="Acme")}, stats, [], tmp_path / "report.html")
    content = output.read_text()
    assert "&lt;script&gt;" in content
    assert 'id="f-etf"' in content
    assert "<!doctype html>" in content


def render(jobs, tmp_path, companies=None, stats=None):
    return render_report(
        jobs,
        companies or {"Acme": Company(name="Acme", growth_drivers=["demand"], recent_news=["2026-07-01 — 8-K"])},
        stats or RunStats(datetime.now().astimezone(), qualifying_jobs=len(jobs)),
        [],
        tmp_path / "report.html",
    ).read_text()


def test_report_contains_every_required_executive_summary_block(tmp_path):
    item = job(description="Semiconductor wafer fab yield and validation work.")
    item.sponsorship = "Moderate sponsorship potential"
    content = render([item], tmp_path)
    assert "Top five opportunities" in content
    assert "Major hiring trends" in content
    assert "Visa and sponsorship observations" in content
    assert "Recommended actions" in content
    assert "expired or removed" in content


def test_report_renders_company_growth_drivers_and_news(tmp_path):
    content = render([job()], tmp_path)
    assert "Current growth drivers" in content
    assert "demand" in content
    assert "Relevant news" in content
    assert "2026-07-01" in content


def test_report_shows_score_penalties(tmp_path):
    item = job()
    item.score_penalties = {"Salary is not employer published": -2.0}
    content = render([item], tmp_path)
    assert "Penalties applied" in content
    assert "Salary is not employer published" in content


def test_market_insights_are_derived_from_the_jobs_found(tmp_path):
    item = job(description="Substation and transmission grid modernisation project.")
    content = render([item], tmp_path)
    assert "Power grid modernisation" in content
    empty = render([], tmp_path)
    assert "no hiring theme can be evidenced" in empty


def test_report_still_renders_when_nothing_qualifies(tmp_path):
    stats = RunStats(datetime.now().astimezone())
    stats.source_errors.append("No company sources are enabled.")
    content = render([], tmp_path, stats=stats)
    assert "No qualifying jobs were found" in content
    assert "No company sources are enabled." in content



def test_identical_openings_collapse_even_with_different_requisition_ids(tmp_path):
    """Employers post one role under several requisitions; that is one job to apply to."""
    from job_finder.pipeline import Pipeline

    config = {
        "_config_dir": str(tmp_path),
        "database_path": "jobs.sqlite3",
        "maximum_job_age_days": 15,
        "minimum_score": 0,
        "search_keywords": ["hardware engineer"],
        "entry_level_terms": ["entry level"],
        "excluded_title_terms": [],
        "preferred_states": ["TX"],
        "excluded_states": ["CA"],
        "cache": {"enabled": False},
        "research": {"enabled": False},
        "company_sources": [
            {"company": "Acme", "ticker": "ACME", "us_headquartered": True, "enabled": True}
        ],
    }
    pipeline = Pipeline(config)

    def posting(unique_id, requisition):
        return Job(
            unique_id=unique_id, company="Acme", title="Hardware Engineer I",
            location="Austin, TX", state="TX", url=f"https://example.com/{unique_id}",
            source="test", requisition_id=requisition, publication_date=date.today(),
            publication_date_confirmed=True,
            description="Entry level PCB design with oscilloscope validation.",
        )

    kept = pipeline.analyze([posting("a", "R-1"), posting("b", "R-2"), posting("c", "R-3")])
    assert len(kept) == 1
    assert kept[0].duplicates_collapsed == 2
    assert pipeline.stats.duplicates_collapsed == 2
