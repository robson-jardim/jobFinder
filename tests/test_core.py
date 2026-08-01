from datetime import date, timedelta

from job_finder.analysis import classify_sponsorship, extract_job_facts
from job_finder.collectors.greenhouse import parse_response
from job_finder.eligibility import (
    classify_arrangement,
    evaluate,
    extract_city,
    extract_state,
    mandatory_experience_years,
    role_matches,
)
from job_finder.models import Company, Job
from job_finder.normalization import canonical_url, job_identity, summarize
from job_finder.scoring import score_job


def config():
    return {
        "maximum_job_age_days": 15,
        "strict_publication_dates": True,
        "search_keywords": ["electronics engineer", "hardware engineer", "test engineer",
                            "systems engineer", "cloud systems engineer"],
        "entry_level_terms": ["entry level", "engineer i", "associate engineer",
                              "new college graduate"],
        "excluded_title_terms": ["senior", "sr", "staff", "principal", "lead", "manager",
                                 "director", "head", "architect", "ii", "iii", "iv"],
        "require_electronics_signal": True,
        "preferred_states": ["TX"],
        "secondary_states": ["NY"],
        "excluded_states": ["CA", "WA"],
    }


def make_job(**overrides):
    values = dict(
        unique_id="1",
        company="Acme",
        title="Electronics Engineer I",
        location="Austin, TX",
        url="https://example.com/jobs/1",
        source="test",
        publication_date=date.today(),
        publication_date_confirmed=True,
        description="Entry level circuit design and validation.",
    )
    values.update(overrides)
    return Job(**values)


def test_date_and_geography_filtering():
    current = date.today()
    assert not evaluate(make_job(), config(), current).disqualified
    assert evaluate(make_job(publication_date=current - timedelta(days=16)), config(), current).disqualified
    assert evaluate(make_job(location="San Jose, CA"), config(), current).disqualified
    assert extract_state("Raleigh, North Carolina") == "NC"


def test_unknown_date_is_excluded_in_strict_mode():
    assert evaluate(make_job(publication_date=None), config(), date.today()).disqualified


def test_unconfirmed_date_is_excluded_in_strict_mode():
    """A date derived from a last-updated timestamp is not a publication date."""
    job = make_job(publication_date_confirmed=False)
    evaluate(job, config(), date.today())
    assert job.disqualified
    assert any("not confirmed" in caution for caution in job.cautions)


def test_district_of_columbia_is_not_washington_state():
    assert extract_state("Washington, DC") == "DC"
    assert extract_state("Washington, D.C.") == "DC"
    assert extract_state("Washington DC") == "DC"
    assert extract_state("Seattle, Washington") == "WA"
    assert extract_state("Washington, PA") == "PA"


def test_state_names_match_longest_first():
    assert extract_state("Morgantown, West Virginia") == "WV"
    assert extract_state("Richmond, Virginia") == "VA"
    assert extract_state("Toronto, ON") == ""


def test_city_is_extracted_from_location():
    assert extract_city("Austin, TX") == "Austin"
    assert extract_city("Remote - US") == ""
    assert extract_city("Texas") == ""


def test_remote_sensing_does_not_make_a_job_remote():
    """The West Coast exclusion must not be bypassed by domain vocabulary."""
    job = make_job(
        location="San Jose, CA",
        description="Entry level. Design remote sensing telemetry and remote I/O hardware.",
    )
    evaluate(job, config(), date.today())
    assert job.arrangement == "onsite"
    assert job.disqualified


def test_anchored_phrases_still_detect_real_remote_and_hybrid_roles():
    assert classify_arrangement(make_job(location="Remote - US")) == "remote"
    assert classify_arrangement(
        make_job(description="This is a fully remote position.")
    ) == "remote"
    assert classify_arrangement(
        make_job(description="We operate a hybrid work schedule.")
    ) == "hybrid"


def test_remote_role_requiring_west_coast_residence_is_excluded():
    job = make_job(
        location="Remote - US",
        description="Entry level fully remote position. You must reside in California.",
    )
    evaluate(job, config(), date.today())
    assert job.disqualified


def test_senior_titles_are_excluded():
    """The brief targets Engineer I / associate / new-grad levels only."""
    for title in ("Staff Hardware Reliability Engineer", "Senior Hardware Engineer",
                  "Principal Electronics Engineer", "Hardware Engineering Manager",
                  "Test Engineer III"):
        job = make_job(title=title, description="PCB design and oscilloscope validation.")
        evaluate(job, config(), date.today())
        assert job.disqualified, title
        assert any("above entry" in caution for caution in job.cautions), title


def test_entry_level_titles_survive_the_seniority_filter():
    for title in ("Electronics Engineer I", "Associate Hardware Engineer",
                  "Hardware Engineer - New College Graduate"):
        job = make_job(title=title, description="PCB design and oscilloscope validation.")
        evaluate(job, config(), date.today())
        assert not job.disqualified, title


def test_numeric_levels_are_treated_like_roman_ones():
    """'Engineer 2' is the same grade as 'Engineer II'; 'Engineer 1' is not."""
    settings = config()
    settings["excluded_title_terms"] = settings["excluded_title_terms"] + ["2", "3", "4", "5"]
    for title in ("Test Engineer 2", "Hardware Engineer 3"):
        job = make_job(title=title, description="PCB design and oscilloscope validation.")
        evaluate(job, settings, date.today())
        assert job.disqualified, title
    for title in ("Test Engineer 1", "Hardware Engineer I"):
        job = make_job(title=title, description="PCB design and oscilloscope validation.")
        evaluate(job, settings, date.today())
        assert not job.disqualified, title
    # A year in the title must not read as a level.
    job = make_job(title="Test Engineer Co-Op - Summer 2027",
                   description="PCB design and oscilloscope validation.")
    evaluate(job, settings, date.today())
    assert not job.disqualified


def test_seniority_matching_does_not_fire_on_substrings():
    job = make_job(title="Hardware Engineer, IIoT Leadership Program",
                   description="PCB design and oscilloscope validation.")
    evaluate(job, config(), date.today())
    assert not job.disqualified


def test_roles_without_electronics_content_are_excluded():
    """Software-shaped roles must not read as electronic engineering."""
    software = [
        ("Cloud Systems Engineer",
         "Entry level. Kubernetes, AWS, python, linux, monitoring and testing."),
        # Both of these reached a live report before the skill needles were tightened.
        ("Systems Engineer",
         "Entry level site reliability engineering. Automation, test coverage, "
         "incident debug, access controls, python and linux."),
        ("Product Security Engineer",
         "Entry level application security. Threat modelling, code review, "
         "test automation, root cause analysis."),
    ]
    for title, description in software:
        job = make_job(title=title, description=description)
        evaluate(job, config(), date.today())
        assert job.disqualified, title
        assert any("No meaningful electronics" in caution for caution in job.cautions), title


def test_hardware_roles_keep_their_electronics_signal():
    job = make_job(
        title="Test Engineer",
        description="Entry level validation using oscilloscopes and logic analyzers on PCB assemblies.",
    )
    evaluate(job, config(), date.today())
    assert not job.disqualified


def test_foreign_postings_are_excluded():
    """A US location must be positively evidenced, not merely un-excluded."""
    for location in ("Katowice, Poland", "Singapore, Singapore",
                     "Monterrey, Nuevo Leon, Mexico", "Cambridge, Ontario, Canada"):
        job = make_job(location=location)
        evaluate(job, config(), date.today())
        assert job.disqualified, location
        assert any("United States" in caution for caution in job.cautions)


def test_us_locations_are_kept():
    for location in ("Mayfield Heights, Ohio, United States", "Austin, TX",
                     "Remote - US", "Milwaukee, Wisconsin"):
        job = make_job(location=location)
        evaluate(job, config(), date.today())
        assert not job.disqualified, location


def test_role_matching_uses_tokens_not_substrings():
    keywords = ["hardware engineer", "electronics engineer"]
    assert role_matches(make_job(title="Hardware Design Engineer"), keywords)
    assert role_matches(make_job(title="Engineer I, Hardware"), keywords)
    assert not role_matches(make_job(title="Account Executive"), keywords)


def test_summary_does_not_truncate_mid_word():
    text = ("Design and validate power electronics hardware. " * 30).strip()
    summary = summarize(text, limit=120)
    assert len(summary) <= 120
    assert summary.endswith(".")


def test_experience_parser():
    assert mandatory_experience_years("Requires 3+ years of professional experience") == 3
    assert mandatory_experience_years("Internship experience preferred") is None


def test_identity_and_canonical_url_remove_tracking():
    first = canonical_url("HTTPS://Example.com/jobs/1/?utm_source=x&ref=y")
    second = canonical_url("https://example.com/jobs/1")
    assert first == second
    # The same posting reached through a tracked link keeps one identity.
    assert job_identity("Acme", "Engineer", "TX", first, "R-1") == job_identity(
        "Acme", "Different", "NY", second, "R-1"
    )
    # Distinct postings stay distinct even when the ATS repeats a requisition value.
    assert job_identity("Acme", "A", "TX", "https://example.com/jobs/1", "R-1") != job_identity(
        "Acme", "B", "TX", "https://example.com/jobs/2", "R-1"
    )


def test_placeholder_requisition_ids_do_not_collapse_a_board():
    """Greenhouse tenants often return one boilerplate value for every posting."""
    company = {"company": "Acme", "board_token": "acme"}
    payload = {
        "jobs": [
            {
                "id": index,
                "title": f"Hardware Engineer {index}",
                "location": {"name": "Boston, MA"},
                "absolute_url": f"https://example.com/{index}",
                "requisition_id": "See Opening ID",
                "first_published": "2026-07-20T12:00:00Z",
                "content": "PCB validation",
            }
            for index in (1, 2, 3)
        ]
    }
    jobs = parse_response(company, payload, date(2026, 7, 21))
    assert len({item.unique_id for item in jobs}) == 3
    assert all(item.requisition_id == "" for item in jobs)


def test_sponsorship_classifier_penalizes_future_language():
    job = make_job(description="Candidates must not require current or future sponsorship.")
    classify_sponsorship(job, Company(name="Acme"))
    assert job.sponsorship == "Sponsorship unlikely"


def test_scoring_is_transparent_and_bounded():
    job = make_job()
    company = Company(name="Acme", industry="Electronics", growth_drivers=["demand"])
    classify_sponsorship(job, company)
    score_job(job, company, config(), date.today())
    assert 0 <= job.score <= 100
    assert set(job.score_breakdown) == {
        "Role relevance", "Entry-level suitability", "Geographic preference",
        "Work authorization and sponsorship", "Company growth and outlook",
        "Learning and career development", "Compensation quality", "Job freshness",
        "Industry and strategy alignment",
    }


def test_salary_is_only_marked_published_when_found_in_description():
    item = make_job(description="Required: bachelor's degree. Salary range: $75,000–$92,000 per year.")
    extract_job_facts(item)
    assert item.salary.employer_published is True
    assert item.salary.minimum == 75000
    assert item.required_qualifications


def test_greenhouse_representative_response():
    company = {"company": "Acme", "board_token": "acme", "etfs": ["QQQ"]}
    payload = {"jobs": [{"id": 42, "title": "Hardware Engineer I",
                        "location": {"name": "Boston, MA"},
                        "absolute_url": "https://example.com/42",
                        "requisition_id": "REQ-4271",
                        "first_published": "2026-07-20T12:00:00Z",
                        "updated_at": "2026-07-27T12:00:00Z",
                        "application_deadline": "2026-08-30",
                        "content": "<p>PCB validation</p>"}]}
    jobs = parse_response(company, payload, date(2026, 7, 21))
    assert jobs[0].requisition_id == "REQ-4271"
    assert jobs[0].description == "PCB validation"
    assert jobs[0].deadline == date(2026, 8, 30)


def test_greenhouse_prefers_first_published_over_updated_at():
    """updated_at only records the last edit, so a repost would look brand new."""
    company = {"company": "Acme", "board_token": "acme"}
    payload = {"jobs": [{"id": 1, "title": "Hardware Engineer I",
                        "location": {"name": "Boston, MA"},
                        "absolute_url": "https://example.com/1",
                        "first_published": "2026-06-02T08:58:57-04:00",
                        "updated_at": "2026-07-27T11:17:30-04:00",
                        "content": "PCB validation"}]}
    jobs = parse_response(company, payload, date(2026, 7, 30))
    assert jobs[0].publication_date == date(2026, 6, 2)
    assert jobs[0].publication_date_confirmed is True


def test_greenhouse_falls_back_to_updated_at_as_unconfirmed():
    company = {"company": "Acme", "board_token": "acme"}
    payload = {"jobs": [{"id": 1, "title": "Hardware Engineer I",
                        "location": {"name": "Boston, MA"},
                        "absolute_url": "https://example.com/1",
                        "updated_at": "2026-07-27T11:17:30-04:00",
                        "content": "PCB validation"}]}
    jobs = parse_response(company, payload, date(2026, 7, 30))
    assert jobs[0].publication_date == date(2026, 7, 27)
    assert jobs[0].publication_date_confirmed is False
