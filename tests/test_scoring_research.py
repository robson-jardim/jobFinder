from datetime import date, timedelta

from job_finder.insights import hiring_themes, recommended_actions, sponsorship_summary
from job_finder.models import Company, Job, RunStats, Salary
from job_finder.research.company_profile import _rating
from job_finder.research.financials import RevenueTrend
from job_finder.research.salary import estimate_salary, parse_published_range, role_family
from job_finder.research.sponsorship import SponsorshipEvidence, canonical_employer, evidence_for
from job_finder.scoring import WEIGHTS, penalties, role_relevance, score_job


def config():
    return {
        "maximum_job_age_days": 15,
        "search_keywords": ["electronics engineer", "hardware engineer", "test engineer"],
        "entry_level_terms": ["entry level", "engineer i", "rotational"],
        "preferred_states": ["TX"],
        "secondary_states": ["NY"],
        "exception_states": ["CO"],
        "excluded_states": ["CA", "WA"],
    }


def make_job(**overrides):
    values = dict(
        unique_id="1", company="Acme", title="Electronics Engineer I",
        location="Austin, TX", state="TX", url="https://example.com/1", source="test",
        publication_date=date.today(), publication_date_confirmed=True,
        description="Entry level engineer i. PCB design, embedded C firmware, oscilloscope work.",
    )
    values.update(overrides)
    return Job(**values)


def researched_company():
    return Company(
        name="Acme", industry="Semiconductors & Related Devices", growth_drivers=["demand"],
        recent_performance="FY2025 revenue of $17.7B", risks=["cyclicality"],
        sources=["https://data.sec.gov/x"], career_assessment="Rotational program with mentorship",
        sponsorship_history="high", everify="yes",
    )


def test_weights_total_one_hundred():
    assert sum(WEIGHTS.values()) == 100


def test_a_strong_job_can_reach_the_full_hundred():
    """Every category must be able to reach its documented maximum."""
    job = make_job(
        description=(
            "Entry level engineer i rotational program with mentorship. PCB design in Altium, "
            "embedded C firmware, FPGA Verilog, oscilloscope and logic analyzer lab work, "
            "power electronics inverter design, analog and digital circuit validation, python, "
            "matlab, git linux, manufacturing yield."
        ),
        salary=Salary(80000, 95000, employer_published=True, confidence="High"),
        everify="Yes",
        sponsorship="High sponsorship potential",
    )
    score_job(job, researched_company(), config(), date.today())
    assert job.score == 100
    for name, value in job.score_breakdown.items():
        assert value <= WEIGHTS[name]


def test_score_stays_within_bounds_for_a_bad_job():
    job = make_job(
        title="Senior Software Engineer", location="San Jose, CA", state="CA",
        publication_date=None, publication_date_confirmed=False,
        description="Requires 8 years of professional experience. Web development only.",
        sponsorship="Sponsorship unlikely", restrictions=["Citizenship restriction"],
    )
    score_job(job, Company(name="Acme"), config(), date.today())
    assert 0 <= job.score <= 100
    assert job.score == 0


def test_role_relevance_is_graded_not_binary():
    hardware = make_job(description="PCB design, FPGA Verilog, oscilloscope, power electronics.")
    bare = make_job(description="General engineering duties.")
    assert role_relevance(hardware, config()) > role_relevance(bare, config())
    assert role_relevance(hardware, config()) <= WEIGHTS["Role relevance"]


def test_pure_software_title_without_hardware_evidence_is_capped():
    job = make_job(title="Software Engineer", description="React, Node, REST APIs.")
    assert role_relevance(job, config()) <= 8


def test_every_spec_penalty_can_fire():
    job = make_job(
        title="Systems Engineer", location="San Jose, CA", state="CA",
        publication_date=None, publication_date_confirmed=False,
        description="Requires 6 years of professional experience.",
        sponsorship="Sponsorship unlikely",
        restrictions=["Export-control eligibility requires individual confirmation",
                      "Citizenship restriction"],
        is_repost=True,
    )
    applied = penalties(job, Company(name="Acme"), config())
    assert len(applied) == 10
    assert all(value < 0 for value in applied.values())


def test_confirmed_recent_job_takes_no_date_penalty():
    applied = penalties(make_job(), researched_company(), config())
    assert not any("Publication date" in key for key in applied)


def test_freshness_decays_to_zero_across_the_window():
    fresh = make_job()
    old = make_job(publication_date=date.today() - timedelta(days=15))
    score_job(fresh, researched_company(), config(), date.today())
    score_job(old, researched_company(), config(), date.today())
    assert fresh.score_breakdown["Job freshness"] == 5.0
    assert old.score_breakdown["Job freshness"] == 0.0


# ------------------------------------------------------------------ salary


def test_published_range_is_parsed_with_period():
    salary = parse_published_range("Salary range: $75,000–$92,000 per year.")
    assert (salary.minimum, salary.maximum, salary.period) == (75000, 92000, "year")
    assert salary.employer_published is True
    assert parse_published_range("No compensation stated.") is None


def test_reversed_range_is_rejected_rather_than_guessed():
    assert parse_published_range("$95,000 to $75,000") is None


def test_thousands_shorthand_is_expanded():
    """A real posting read '$110-135K'; the K used to be dropped entirely."""
    salary = parse_published_range("The salary range for this position is: Level III: $110-135K")
    assert (salary.minimum, salary.maximum) == (110000, 135000)
    assert parse_published_range("$145K - $170K").minimum == 145000


def test_implausible_ranges_are_rejected_not_published():
    # Would otherwise be reported as a $110/year salary.
    assert parse_published_range("$110-$135 per year") is None
    assert parse_published_range("$2 - $5 per hour") is None
    assert parse_published_range("$900 to $1,200 per hour") is None
    # Genuine hourly and annual ranges still parse.
    assert parse_published_range("$28 - $34 per hour").period == "hour"
    assert parse_published_range("$95,000 - $120,000 per year").minimum == 95000


def test_role_family_buckets_titles():
    assert role_family("Electrical Test Engineer") in ("electrical", "test")
    assert role_family("Chief of Staff") == "engineering"


def test_estimate_is_only_made_with_comparable_history_and_is_labelled():
    history = [
        {"family": "hardware", "state": "TX", "period": "year", "minimum": 80000, "maximum": 100000},
        {"family": "hardware", "state": "TX", "period": "year", "minimum": 90000, "maximum": 110000},
    ]
    job = make_job(title="Hardware Engineer")
    estimate_salary(job, history)
    assert job.salary.employer_published is False
    assert job.salary.confidence == "Low"
    assert "estimate" in job.salary.method.lower()
    assert job.salary.display.startswith("Estimated")


def test_no_estimate_is_invented_without_comparables():
    job = make_job(title="Hardware Engineer")
    estimate_salary(job, [])
    assert job.salary.minimum is None
    assert job.salary.display == "Not published"


def test_employer_published_salary_is_never_overwritten_by_an_estimate():
    job = make_job(salary=Salary(70000, 80000, employer_published=True))
    estimate_salary(job, [
        {"family": "electronics", "state": "TX", "period": "year", "minimum": 200000, "maximum": 300000},
    ] * 5)
    assert job.salary.minimum == 70000
    assert job.salary.employer_published is True


# ------------------------------------------------------- research and insights


def test_revenue_trend_labels_projection_as_an_estimate():
    trend = RevenueTrend(points=[(2021, 1.0e9), (2025, 2.0e9)], tag="Revenues")
    assert trend.growth > 0
    assert "estimate" in trend.outlook().lower()
    assert "not a fact" in trend.outlook().lower()


def test_empty_revenue_trend_does_not_assert_anything():
    trend = RevenueTrend()
    assert trend.describe() == "Not researched"
    assert "unavailable" in trend.outlook().lower()


def test_sponsorship_evidence_is_unknown_without_a_dataset():
    evidence = evidence_for("Texas Instruments Incorporated", {})
    assert evidence.everify == "unknown"
    assert evidence.history == "unknown"
    assert "no E-Verify" in evidence.describe()


def test_employer_names_normalise_across_datasets():
    assert canonical_employer("Texas Instruments Incorporated") == canonical_employer("TEXAS INSTRUMENTS, INC.")


def test_sponsorship_history_buckets_by_filing_volume():
    assert SponsorshipEvidence(h1b_filings=40).history == "high"
    assert SponsorshipEvidence(h1b_filings=5).history == "moderate"
    assert SponsorshipEvidence(h1b_filings=0).history == "unknown"


def test_rating_reflects_only_evidence_actually_retrieved():
    assert _rating(Company(name="A")) == "Not rated — no evidence retrieved"
    assert "Promising" in _rating(researched_company() and Company(
        name="A", recent_news=["x"], recent_performance="FY2025", everify="yes",
        sponsorship_history="high"))


def test_hiring_themes_are_evidenced_by_the_jobs_found():
    jobs = [
        make_job(description="Semiconductor wafer fab yield work."),
        make_job(description="Substation and transmission grid modernisation."),
    ]
    themes = {item["theme"] for item in hiring_themes(jobs)}
    assert "Semiconductors" in themes
    assert "Power grid modernisation" in themes
    assert hiring_themes([]) == []


def test_sponsorship_summary_counts_classifications():
    jobs = [make_job(sponsorship="Unknown"), make_job(sponsorship="Unknown"),
            make_job(sponsorship="High sponsorship potential", restrictions=["Citizenship restriction"])]
    summary = sponsorship_summary(jobs)
    assert dict(summary["counts"])["Unknown"] == 2
    assert summary["restricted_total"] == 1


def test_recommended_actions_explain_an_empty_report():
    actions = recommended_actions([], RunStats(generated_at=None))
    assert len(actions) == 1
    assert "test-sources" in actions[0]
