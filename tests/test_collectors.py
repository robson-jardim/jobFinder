import json
from datetime import date

import pytest

from job_finder.collectors.etf_holdings import (
    parse_holdings_csv,
    parse_holdings_nasdaq,
    parse_holdings_vanguard,
    source_for,
    valid_ticker,
)
from job_finder.collectors.http import HttpClient, RobotsDisallowed
from job_finder.collectors.workday import parse_response as workday_response
from job_finder.discovery import (
    GENERIC_SLUGS,
    Candidate,
    audit_sources,
    board_slugs,
    distinctive,
    flag_ambiguous_tokens,
    names_match,
    slug_words,
)
from job_finder.research.sec import recent_filings, user_agent

ARK_CSV = """date,fund,company,ticker,cusip,shares,market value ($),weight (%)
07/30/2026,ARKQ,TESLA INC,TSLA,88160R101,"583,759","$174,146,984.88",9.78%
07/30/2026,ARKQ,TERADYNE INC,TER,880770102,"336,383","$107,412,000.00",6.03%
07/30/2026,ARKQ,CASH AND/OR DERIVATIVES,-,,,"$1,000.00",0.01%
"""


def test_ark_csv_parses_and_drops_cash_rows():
    holdings = parse_holdings_csv(ARK_CSV, "ARKQ")
    assert [item.ticker for item in holdings] == ["TSLA", "TER"]
    assert holdings[0].etf == "ARKQ"


def test_csv_parser_skips_disclaimer_lines_before_the_header():
    text = "Holdings are subject to change.\n\n" + ARK_CSV
    assert len(parse_holdings_csv(text, "ARKQ")) == 2


def test_vanguard_json_holdings():
    payload = json.dumps(
        {"fund": {"entity": [
            {"ticker": "XOM", "longName": "Exxon Mobil Corp."},
            {"ticker": "", "longName": "Cash"},
        ]}}
    )
    holdings = parse_holdings_vanguard(payload, "VDE")
    assert [(item.ticker, item.company) for item in holdings] == [("XOM", "Exxon Mobil Corp.")]


def test_nasdaq_constituents():
    payload = json.dumps(
        {"data": {"data": {"rows": [{"symbol": "NVDA", "companyName": "NVIDIA Corporation"}]}}}
    )
    assert parse_holdings_vanguard.__name__  # parsers are independent
    assert [item.ticker for item in parse_holdings_nasdaq(payload, "QQQ")] == ["NVDA"]


def test_valid_ticker_rejects_placeholders():
    assert valid_ticker("TSLA")
    assert valid_ticker("BRK.B")
    assert not valid_ticker("-")
    assert not valid_ticker("CASH")
    assert not valid_ticker("")


def test_holdings_source_prefers_environment_override(monkeypatch):
    monkeypatch.setenv("ETF_GRID_URL", "/tmp/grid.csv")
    assert source_for("GRID")["url"] == "/tmp/grid.csv"
    monkeypatch.delenv("ETF_GRID_URL")
    assert source_for("GRID", {"etf_holdings": {"GRID": "/tmp/other.csv"}})["url"] == "/tmp/other.csv"


def test_symbols_without_a_structured_source_are_reported_rather_than_scraped():
    """First Trust (GRID) publishes only HTML; Invesco (TAN) 406s non-browser clients."""
    assert source_for("GRID")["url"] == ""
    assert source_for("TAN")["url"] == ""
    assert source_for("UNKNOWN_SYMBOL")["url"] == ""


def test_spy_resolves_through_a_same_index_structured_source():
    source = source_for("SPY")
    assert source["format"] == "vanguard"
    assert "VOO" in source["url"]


WORKDAY_POSTINGS = [
    {"title": "Electrical Engineer", "externalPath": "/job/Ohio/Electrical-Engineer_R1",
     "locationsText": "Mayfield Heights, Ohio", "bulletFields": ["R1"]},
    {"title": "Test Engineer", "externalPath": "/job/Texas/Test-Engineer_R2",
     "locationsText": "Austin, Texas", "bulletFields": ["R2"]},
]
WORKDAY_DETAILS = {
    "/job/Ohio/Electrical-Engineer_R1": {"jobPostingInfo": {
        "title": "Electrical Engineer", "location": "Mayfield Heights, Ohio",
        "jobDescription": "<p>Entry level power electronics validation.</p>",
        "jobReqId": "R26-100", "startDate": "2026-07-20", "endDate": "2026-08-30",
        "timeType": "Full time", "remoteType": "Hybrid",
        "externalUrl": "https://acme.wd1.myworkdayjobs.com/ext/job/Ohio/Electrical-Engineer_R1"}},
    "/job/Texas/Test-Engineer_R2": {"jobPostingInfo": {
        "title": "Test Engineer", "location": "Austin, Texas",
        "jobDescription": "Validation and hardware debugging.",
        "jobReqId": "R26-101", "startDate": "2026-07-25", "remoteType": "Remote",
        "externalUrl": "https://acme.wd1.myworkdayjobs.com/ext/job/Texas/Test-Engineer_R2"}},
}


def test_workday_uses_start_date_deadline_and_declared_arrangement():
    company = {"company": "Acme", "tenant": "acme", "site": "ext", "etfs": ["GRID"]}
    jobs = workday_response(company, WORKDAY_POSTINGS, WORKDAY_DETAILS, date(2026, 7, 30))
    assert len(jobs) == 2
    assert len({job.unique_id for job in jobs}) == 2
    assert jobs[0].publication_date == date(2026, 7, 20)
    assert jobs[0].publication_date_confirmed is True
    assert jobs[0].deadline == date(2026, 8, 30)
    assert jobs[0].requisition_id == "R26-100"
    # remoteType is authoritative and must survive the text-based classifier.
    assert jobs[0].arrangement == "hybrid"
    assert jobs[1].arrangement == "remote"
    assert jobs[0].description == "Entry level power electronics validation."


def test_board_slugs_strip_corporate_suffixes():
    assert "texasinstruments" in board_slugs("Texas Instruments Incorporated")
    assert "aurorainnovation" in board_slugs("Aurora Innovation, Inc.")
    assert board_slugs("Inc.") == []


def test_descriptive_words_are_kept_when_building_slugs():
    """Stripping them turned 'American International Group' into 'american',
    which is a real but unrelated Workday tenant."""
    slugs = board_slugs("American International Group, Inc.")
    assert "americaninternationalgroup" in slugs
    assert "american" not in slugs
    assert "internationalbusinessmachines" in board_slugs("International Business Machines Corp")


def test_initialisms_are_rejected_but_genuine_short_tenants_survive():
    """'ch' from 'C. H. Robinson' is Honda Canada's tenant; 'kla' really is KLA's."""
    assert not distinctive("ch", slug_words("C. H. Robinson Worldwide, Inc."))
    assert not distinctive("ge", slug_words("G E Company"))
    assert distinctive("kla", slug_words("Kla Corp"))
    assert distinctive("intel", slug_words("Intel Corp"))
    assert distinctive("chrobinsonworldwide", slug_words("C. H. Robinson Worldwide, Inc."))


def test_audit_flags_already_written_entries_that_break_the_rules():
    sources = [
        {"company": "C. H. Robinson Worldwide, Inc.", "tenant": "ch", "enabled": True},
        {"company": "American International Group, Inc.", "tenant": "american", "enabled": True},
        {"company": "Kla Corp", "tenant": "kla", "enabled": True},
        {"company": "Datadog, Inc.", "board_token": "datadog", "enabled": True},
        {"company": "No Board Yet", "enabled": False},
    ]
    flagged = audit_sources(sources)
    assert [item[0]["company"] for item in flagged] == [
        "C. H. Robinson Worldwide, Inc.",
        "American International Group, Inc.",
    ]
    assert "cannot identify" in flagged[0][1]


def test_generic_single_word_slugs_are_rejected():
    for name in ("American International Group, Inc.", "National Fuel Gas Co",
                 "Air Products & Chemicals, Inc.", "Space Exploration Technologies Corp"):
        assert not any(slug in GENERIC_SLUGS for slug in board_slugs(name)), name
    # Distinctive single-word names are still probed.
    assert "intel" in board_slugs("Intel Corp")
    assert "micron" in board_slugs("Micron Technology Inc")


def test_board_name_must_identify_the_registrant():
    """A bare first-word slug lands on someone else's board more often than not."""
    assert names_match("Kodiak", "Kodiak AI, Inc.")
    assert names_match("Datadog", "Datadog, Inc.")
    assert names_match("Aurora Innovation", "Aurora Innovation, Inc.")
    # Real collisions observed against the live Greenhouse API:
    assert not names_match("Archer Veterinary Clinic", "Archer Aviation Inc.")
    assert not names_match("Sonja Inc.", "New Fortress Energy Inc.")
    assert not names_match("Space Programs", "Space Exploration Technologies Corp")
    assert not names_match("", "Anything Inc.")
    # Containment alone let a gaming company's board claim Super Micro Computer.
    assert not names_match("Super Technologies", "Super Micro Computer, Inc.")
    # A name covering at least half the identity is still accepted.
    assert names_match("Rockwell", "Rockwell Automation, Inc")


def test_ambiguous_board_token_disables_both_claimants():
    shared = [
        Candidate(ticker="KDK", company="Kodiak AI, Inc.", us_headquartered=True,
                  ats="greenhouse", board_token="kodiak", verified=True),
        Candidate(ticker="KGS", company="Kodiak Gas Services, Inc.", us_headquartered=True,
                  ats="greenhouse", board_token="kodiak", verified=True),
        Candidate(ticker="DDOG", company="Datadog, Inc.", us_headquartered=True,
                  ats="greenhouse", board_token="datadog", verified=True),
    ]
    flagged = flag_ambiguous_tokens(shared)
    assert flagged[0].verified is False and flagged[1].verified is False
    assert "more than one company" in flagged[0].note
    assert flagged[2].verified is True


def test_known_tickers_are_skipped_so_adding_an_etf_is_cheap(monkeypatch):
    from job_finder import discovery

    monkeypatch.setattr(
        discovery, "collect_holdings",
        lambda symbols, client, config: (
            [discovery_holding("SPY", "Apple Inc.", "AAPL"),
             discovery_holding("SPY", "Nvidia Corp", "NVDA")],
            [],
        ),
    )
    probed = []
    monkeypatch.setattr(discovery.sec, "client_for", lambda config, template: template)
    monkeypatch.setattr(discovery.sec, "ticker_map", lambda client: {})
    monkeypatch.setattr(discovery, "probe_board",
                        lambda company, client: probed.append(company) or ("", "", "", False))
    monkeypatch.setattr(discovery, "probe_workday", lambda company, client: None)

    candidates, _ = discovery.discover(["SPY"], None, {}, known_tickers={"AAPL"})
    assert [item.ticker for item in candidates] == ["NVDA"]


def discovery_holding(etf, company, ticker):
    from job_finder.collectors.etf_holdings import Holding

    return Holding(etf=etf, company=company, ticker=ticker)


def test_workday_sites_are_read_from_the_tenant_robots_file(monkeypatch):
    """robots.txt publishes site names as Sitemap directives."""
    from job_finder.collectors.http import HttpClient
    from job_finder.discovery import probe_workday

    client = HttpClient(delay_seconds=0)
    robots = (
        "Sitemap: https://acme.wd1.myworkdayjobs.com/External_Acme/siteMap.xml\n"
        "Sitemap: https://acme.wd1.myworkdayjobs.com/Acme-Early-Careers/siteMap.xml\n"
    )

    class Text:
        text = robots

    class Jobs:
        @staticmethod
        def json():
            return {"jobPostings": [{"title": "Hardware Engineer"}]}

    monkeypatch.setattr(client, "get", lambda url, **k: Text())
    monkeypatch.setattr(client, "post_json", lambda url, payload, **k: Jobs())
    tenant, site, host = probe_workday("Acme Corporation", client)
    assert tenant == "acme" and host == "wd1"
    # An early-careers site is preferred when the tenant publishes one.
    assert site == "Acme-Early-Careers"


def test_workday_candidate_emits_tenant_and_site_not_a_board_token():
    candidate = Candidate(ticker="ADI", company="Analog Devices Inc", us_headquartered=True,
                          ats="workday", tenant="analogdevices", site="External", host="wd1",
                          verified=True)
    source = candidate.to_source()
    assert source["ats"] == "workday"
    assert source["tenant"] == "analogdevices" and source["site"] == "External"
    assert "board_token" not in source
    assert source["enabled"] is True


def test_unverified_candidates_are_written_disabled_with_a_warning():
    unverified = Candidate(ticker="ACHR", company="Archer Aviation Inc.", us_headquartered=True,
                           ats="greenhouse", board_token="archer", verified=False,
                           note="Board 'archer' does not confirm it belongs to this company")
    source = unverified.to_source()
    assert source["enabled"] is False
    assert "confirm_before_enabling" in source

    verified = Candidate(ticker="DDOG", company="Datadog, Inc.", us_headquartered=True,
                         ats="greenhouse", board_token="datadog", verified=True)
    assert verified.to_source()["enabled"] is True
    assert "confirm_before_enabling" not in verified.to_source()


def test_sec_user_agent_carries_a_contact_address():
    assert "@" in user_agent({"contact_email": "someone@example.com"})
    assert "someone@example.com" in user_agent({"contact_email": "someone@example.com"})


def test_recent_filings_builds_resolvable_urls():
    submissions = {"filings": {"recent": {
        "form": ["4", "10-K", "8-K"],
        "filingDate": ["2026-07-01", "2026-02-14", "2026-07-20"],
        "accessionNumber": ["0000-00-000000", "0000097476-26-000012", "0000097476-26-000030"],
        "primaryDocument": ["x.htm", "txn-20251231.htm", "txn-8k.htm"],
    }}}
    filings = recent_filings(submissions, "0000097476")
    assert [item.form for item in filings] == ["10-K", "8-K"]
    assert filings[0].url.endswith("/97476/000009747626000012/txn-20251231.htm")


def test_robots_disallow_blocks_a_request(monkeypatch):
    client = HttpClient(delay_seconds=0)

    class Response:
        status_code = 200
        text = "User-agent: *\nDisallow: /\n"

    monkeypatch.setattr(client.session, "get", lambda *a, **k: Response())
    assert client.robots_allows("https://blocked.example/thing") is False
    with pytest.raises(RobotsDisallowed):
        client.get("https://blocked.example/thing")
    # The documented holdings exemption bypasses the check, and nothing else does.
    assert client.robots_allows("https://blocked.example/other") is False


def test_missing_robots_txt_means_no_rules(monkeypatch):
    client = HttpClient(delay_seconds=0)

    class Response:
        status_code = 404
        text = ""

    monkeypatch.setattr(client.session, "get", lambda *a, **k: Response())
    assert client.robots_allows("https://open.example/thing") is True


def test_forbidden_robots_txt_is_treated_as_disallow_all(monkeypatch):
    client = HttpClient(delay_seconds=0)

    class Response:
        status_code = 403
        text = ""

    monkeypatch.setattr(client.session, "get", lambda *a, **k: Response())
    assert client.robots_allows("https://guarded.example/thing") is False


def test_cache_round_trip(tmp_path):
    client = HttpClient(cache_dir=tmp_path, delay_seconds=0)
    client._write_cache("GET", "https://example.com/a", None, '{"ok": true}')
    cached = client._read_cache("GET", "https://example.com/a", None)
    assert cached is not None and cached.json() == {"ok": True}
    assert client._read_cache("GET", "https://example.com/b", None) is None


def test_expired_cache_entry_is_ignored(tmp_path):
    client = HttpClient(cache_dir=tmp_path, cache_ttl_seconds=0, delay_seconds=0)
    client._write_cache("GET", "https://example.com/a", None, "{}")
    assert client._read_cache("GET", "https://example.com/a", None) is None
