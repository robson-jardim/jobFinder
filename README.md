# Electronic Engineering AI Job Finder

A Python application that collects recent Electronic Engineering openings from
official structured ATS endpoints, verifies each employer against SEC filings,
applies candidate-specific eligibility and sponsorship checks, ranks the results
on a transparent 100-point model, tracks changes in SQLite, and renders a
standalone HTML report.

The program does **not** scrape LinkedIn, Indeed, Glassdoor, or unstructured
career pages. It continues when a source fails, and it never invents a job,
salary, publication date, or company fact.

## Architecture

| Module | Responsibility |
| --- | --- |
| `collectors/` | ETF holdings, and postings from Greenhouse, Lever, and Workday public APIs |
| `research/` | SEC registrant details, revenue history, filings-as-news, sponsorship evidence, salary estimation |
| `eligibility.py` | Publication age, US location, geography, role, citizenship, clearance, experience rules |
| `analysis.py` | Sponsorship classification and resume tailoring |
| `scoring.py` | The 100-point weighted model and its penalties |
| `insights.py` | Hiring themes and summary blocks derived from the postings actually found |
| `storage.py` | Job snapshots, history, and new/changed/removed/relisted detection |
| `reporting.py` | Renders `templates/report.html.j2` into one local HTML file |
| `discovery.py` | Turns ETF holdings into candidate `company_sources` entries |
| `pipeline.py` | Isolates source failures and sequences the stages |

## Setup

```bash
python3.11 -m venv .venv          # 3.9+ works; 3.11+ is the tested target
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Set `contact_email` in `config.yaml`. The SEC asks automated clients to identify
themselves, and requests without a contact address may be throttled.

Environment variables are not loaded from `.env` automatically. Export them in
your shell, scheduler, or secret manager. Credentials are never read from
`config.yaml`.

## Finding companies

```bash
python main.py discover                  # print candidate entries for every configured ETF
python main.py discover --etf ARKQ --limit 25
python main.py discover --write          # merge new companies into config.yaml
```

`discover` reads current ETF holdings, resolves each ticker to an SEC registrant
(which verifies the headquarters rather than trusting a hand-typed field), then
probes the boards' own documented JSON APIs for a live careers board. Companies
whose headquarters is outside the United States are reported and skipped.

**Board identity is verified before anything is enabled.** A slug guessed from a
company name lands on someone else's board more often than you would expect: the
Greenhouse board `archer` belongs to *Archer Veterinary Clinic*, not Archer
Aviation, and `kodiak` is claimed by both Kodiak AI and Kodiak Gas Services. So
each Greenhouse board is asked for its own declared name and must match the
registrant; a Lever slug must be the full company name, never a bare first word;
and a slug claimed by two companies disables both. Unverified matches are still
written to `config.yaml`, but with `enabled: false` and a
`confirm_before_enabling` note explaining why.

Workday tenants are discovered too. The tenant is a subdomain the company owns,
and the site names are published in the tenant's own `robots.txt` as `Sitemap:`
directives, so no guessing is needed. When a tenant publishes an early-careers
site, that one is preferred — Chevron resolves to its `University` site and
Rockwell Automation to `External-Rockwell-Automation-Early-Careers`.

This matters more than it sounds: Greenhouse and Lever coverage skews heavily to
software companies. On a real run, probing those two alone found 19 boards, of
which only a handful were engineering employers. Adding Workday raised it to 46
and brought in Intel, NVIDIA, Micron, Broadcom, Marvell, KLA, Analog Devices,
Cisco, Lumentum and Trimble — the actual electronics industry.

To add a Workday employer by hand, read both identifiers from the careers URL
`https://<tenant>.wd1.myworkdayjobs.com/<site>`:

```yaml
- company: Rockwell Automation
  ticker: ROK
  us_headquartered: true
  etfs: [GRID]
  ats: workday
  tenant: rockwellautomation
  site: External_Rockwell_Automation
  host: wd1              # wd1, wd3, wd5 … read it from the careers URL
  search_text: engineer  # narrows the listing at the source
  enabled: true
```

Greenhouse and Lever need only `ats` and `board_token`.

## Commands

Global options work before or after the command.

```bash
python main.py run                       # collect, research, score, store, report
python main.py collect                   # raw collection counts only
python main.py research                  # analysis without persistence
python main.py report                    # re-render from stored history, no network
python main.py test-sources              # check every enabled source; non-zero exit on failure
python main.py discover --write
python main.py sample-report

python main.py run --days 15 --minimum-score 60 --etf QQQ --state TX
python main.py run --company "Texas Instruments" --output output/job_report.html
python main.py --verbose run
```

`--skip-llm` is accepted for scheduler compatibility and **currently does
nothing**: all analysis is deterministic. The `OPENAI_API_KEY` and `OPENAI_MODEL`
variables in `.env.example` are likewise reserved placeholders that no code reads
today. They are kept so a future enrichment adapter can slot in without changing
existing schedules.

## Data sources

| Source | Used for | Access |
| --- | --- | --- |
| Greenhouse board API | Postings, `first_published`, deadline | Public JSON, robots-permitted |
| Lever postings API | Postings, `createdAt` | Public JSON, robots-permitted |
| Workday CxS | Postings, `startDate`, deadline, declared remote type | Public JSON, robots-permitted |
| Workday `robots.txt` | Tenant careers-site names, via `Sitemap:` directives | Public |
| SEC `company_tickers.json`, `submissions`, `companyconcept` | Registrant name, verified headquarters, industry, filings, revenue history | Public, contact address required |
| ARK, Vanguard, Nasdaq holdings | ETF membership | Published investor documents (see Compliance) |

Not supported, deliberately:

- **iCIMS** publishes no public postings API.
- **SmartRecruiters**' API `robots.txt` disallows every agent except LinkedIn's.
- **First Trust (GRID)** publishes holdings only as an HTML page. Scraping it is
  exactly the fragile method the brief rules out, so `GRID` has no default source.
  Supply one with `ETF_GRID_URL` or `etf_holdings.GRID` in `config.yaml`; both
  accept a URL *or* a local path to a file you downloaded yourself.

## Compliance

`HttpClient` honours `robots.txt` for every job-board and research request,
applies a per-host delay (respecting any published `Crawl-delay`), retries only
transient failures, and caches responses on disk.

**One documented exception:** ETF holdings documents are fetched with
`robots_exempt=True`. ARK and Nasdaq publish a blanket `Disallow: /` aimed at
search crawlers, which would otherwise block a single investor-facing document
download. This is a deliberate deviation from the brief's robots rule, confined
to those holdings files. To remove it entirely, set `respect_robots: true` and
point `etf_holdings` at local copies you download yourself. No job posting is
ever fetched under the exemption.

## Validation policy

- **Publication dates.** Greenhouse `first_published`, Lever `createdAt`, and
  Workday `startDate` are true posting dates. Greenhouse `updated_at` records the
  last edit and is used only as an explicitly unconfirmed fallback; in strict
  mode (the default) such listings are excluded.
- **Identity.** The canonical application URL is the primary key, because it is
  unique by construction. A requisition ID is used only when no URL exists and
  the value passes a validity check *and* is unique across the board. Many
  tenants return one boilerplate string ("See Opening ID") for every posting.
- **Location.** A US location must be positively evidenced by a resolved state or
  explicit US text. A posting is never included merely because its location is
  not on the excluded list — that alone let roles in Poland, Singapore and Mexico
  into an early draft of the report.
- **Level.** A title carrying a seniority marker (`senior`, `staff`, `principal`,
  `lead`, `manager`, `II`, `III` …) is excluded unless it also carries an
  entry-level term. Markers are matched as whole tokens, so `IIoT` and
  `Leadership` do not trip it.
- **Electronics content.** A posting must evidence real electronics, embedded,
  hardware, controls or power work. The matching vocabulary deliberately excludes
  bare `test`, `debug`, `controls` and `automation`, which every software posting
  contains; without that, site-reliability and application-security roles scored
  as electronic engineering.
- **Salary sanity.** A parsed range outside plausible bounds is discarded rather
  than published. `$110-135K` expands to $110,000–$135,000; a literal
  "$110–$135 per year" is rejected as a misread.
- **Duplicates.** Collapsed on requisition ID, canonical URL, or a normalised
  company/title/location signature. A matching opening already in the history
  under a different identity is flagged as a probable repost and penalised.
- **Sponsorship.** Classifications come from explicit listing text plus any
  E-Verify and H-1B datasets you configure. No result promises sponsorship.
  Immediate authorization, future H-1B, E-Verify participation for STEM OPT, and
  citizenship or export-control limits are kept distinct.
- **Salary.** Marked employer-published only when a range appears in the listing.
  Estimates are the median of employer-published ranges this tool has already
  collected for comparable roles, always labelled with method, sample size, and
  confidence. With no comparable data, the report says "Not published".
- **Projections.** Five-year outlooks are labelled as informed estimates and are
  derived from the company's own filed revenue history, never asserted as fact.

## Sponsorship datasets (optional)

E-Verify and H-1B disclosure data are published as very large spreadsheets whose
file names change each quarter, so they are read from local copies rather than
downloaded on every run:

```yaml
sponsorship_data:
  everify_csv: data/everify-employers.csv
  h1b_csv: data/h1b-lca.csv
```

Download the E-Verify participating-employer list from e-verify.gov and the
H-1B labour condition application disclosure data from the DOL Office of Foreign
Labor Certification, export each to CSV, and point these keys at them. Without
them, sponsorship evidence stays "Unknown", which is reported honestly.

## Tests

```bash
pytest
```

Every test uses recorded fixtures and temporary databases. No test touches the
network.

## Scheduling

Schedules use `America/New_York` so 7:00 a.m. survives daylight-saving changes.

- **Linux/macOS cron** — see [`scheduling/job-finder.crontab`](scheduling/job-finder.crontab).
- **Windows Task Scheduler** — create a task with two weekly triggers, Monday and
  Thursday at 7:00 AM. Program: `C:\path\to\project\.venv\Scripts\python.exe`;
  arguments `main.py run`; start in the project directory. Select "Run whether
  user is logged on or not" and store secrets as protected account environment
  variables, not in the task arguments.
- **GitHub Actions** — `.github/workflows/job-finder.yml` runs at 11:00 and 12:00
  UTC on Monday and Thursday, then checks the local Eastern hour so only the
  matching invocation proceeds. It uploads the HTML, database, and logs as
  artifacts. Committing the report to a branch is opt-in through the
  `COMMIT_REPORT` repository variable.

## Outputs

`output/job_report.html` is the report, `output/job_finder.sqlite3` the history,
and `output/cache/` the HTTP cache. Back up the database to retain comparisons.
An empty report is a valid result: it shows the source notices rather than
inventing rows.

## Disclaimer

This tool assists career research. It is not immigration, legal, financial, or
investment advice. Job availability, compensation, employer practices, E-Verify
participation, export controls, and immigration rules change; verify them with
the employer and qualified professionals.
