    # Electronic Engineering Entry-Level Job Finder

## Objective

Create a production-ready Python application that automatically finds, evaluates, ranks, and reports the best entry-level job opportunities for a recent or upcoming Electronic Engineering graduate.

The application must run twice per week and generate a professional, easy-to-read HTML report containing only newly published and relevant job openings.

## Candidate Profile

Use the following candidate profile when evaluating job fit:

- Citizenship: Brazilian
- Status: International student in the United States
- Degree: STEM bachelor’s degree related to Electronic Engineering
- Expected graduation: December 2026
- Work authorization: Eligible for up to approximately four years of U.S. work authorization through F-1 OPT and the STEM OPT extension, subject to applicable requirements
- Immediate sponsorship requirement: No
- Long-term sponsorship preference: Strongly preferred
- Sponsorship limitation: A company not currently offering sponsorship should not automatically be excluded, but sponsorship history and future likelihood must affect the ranking
- Career level:
  - Entry level
  - University graduate
  - New college graduate
  - Early career
  - Engineer I
  - Associate engineer
  - Rotational engineering program
  - Internship or co-op only when it clearly supports a December 2026 graduate and may convert into full-time employment

## Target Roles

Search for positions related to Electronic Engineering, including:

- Electronics Engineer
- Electrical Engineer
- Hardware Engineer
- Embedded Systems Engineer
- Firmware Engineer
- Systems Engineer
- Test Engineer
- Validation Engineer
- Verification Engineer
- Controls Engineer
- Automation Engineer
- Power Electronics Engineer
- Semiconductor Engineer
- Field Applications Engineer
- Product Engineer
- Manufacturing Engineer
- Reliability Engineer
- RF Engineer
- Signal Integrity Engineer
- PCB Design Engineer
- Robotics Engineer
- Mechatronics Engineer
- Energy Systems Engineer
- Grid Engineer
- Battery Systems Engineer
- Entry-level engineering rotational programs

Exclude roles that:

- Require more than two years of mandatory professional experience, unless clearly labeled entry level
- Require an active U.S. security clearance
- Explicitly require U.S. citizenship or permanent residency
- Are primarily software-development roles with no meaningful electronics, embedded, hardware, controls, energy, semiconductor, or electrical-engineering component
- Are located on the U.S. West Coast or in western states, unless the position is remote and can be performed from an approved eastern or central U.S. location
- Were published more than 15 calendar days before the report date
- Are no longer active
- Are duplicates or reposts of the same position

## Target Companies

Prioritize companies that are currently included in one or more of the following ETFs:

- Invesco QQQ Trust — QQQ
- ARK Autonomous Technology & Robotics ETF — ARKQ
- Vanguard Energy ETF — VDE
- First Trust NASDAQ Clean Edge Smart Grid Infrastructure Index Fund — GRID

The program must obtain the most current publicly available holdings for each ETF at runtime whenever possible.

For every company, identify:

- ETF or ETFs in which the company appears
- Company name
- Stock ticker
- Corporate headquarters
- Whether the headquarters is in the United States
- Industry and engineering focus
- Company mission
- Recent business performance
- Growth drivers
- Risks and challenges
- Five-year outlook
- Recent engineering investments
- Relevant product launches, facilities, acquisitions, partnerships, or expansion plans
- Recent layoffs or hiring slowdowns, when applicable
- Indicators of whether the company is a strong place to begin an engineering career

Only include companies headquartered in the United States.

## Geographic Preferences

Prioritize jobs in this order:

### Tier 1 — Preferred States

- Florida
- Texas
- New York
- Massachusetts
- North Carolina

### Tier 2 — Other Strong Eastern or Central Technology Markets

Examples include:

- New Jersey
- Pennsylvania
- Virginia
- Maryland
- Washington, D.C.
- Georgia
- Tennessee
- Ohio
- Michigan
- Illinois
- Indiana
- Wisconsin
- Minnesota
- Colorado only when there is an exceptional fit and no clearly better eastern or central option

### Tier 3 — Remote or Hybrid

Include remote or hybrid positions only when:

- The candidate can legally work from an eastern or central U.S. state
- The employer does not require residence on the West Coast
- The role provides meaningful engineering experience

Exclude positions based primarily in:

- California
- Washington
- Oregon
- Nevada
- Arizona
- Other western locations that would require relocation to the West

## Job Sources

Search reliable and legally accessible sources, prioritizing:

1. Official company career websites
2. Company applicant-tracking systems, such as:
   - Workday
   - Greenhouse
   - Lever
   - iCIMS
   - SmartRecruiters

3. Public job-search APIs
4. LinkedIn, Indeed, Glassdoor, Handshake, or other job platforms only when permitted by their terms, robots rules, and available APIs

Do not build fragile or prohibited scraping methods.

Use official career pages as the primary source of truth.

## Publication-Date Requirement

Only include jobs published within the last 15 calendar days.

For each job:

- Capture the original publication date when available
- Capture the date the opening was first detected by the application
- Do not treat a refreshed or reposted listing as new unless there is evidence that it is a genuinely new requisition
- Mark the publication date as “Not confirmed” when it cannot be reliably verified
- Exclude positions with an unconfirmed date unless there is strong evidence that the listing is recent

## Visa and Sponsorship Analysis

For each company and job, evaluate the candidate’s immigration compatibility.

Research available evidence such as:

- Whether the employer participates in E-Verify
- Whether the employer has a history of filing H-1B petitions
- Whether the company mentions sponsorship in the job description
- Whether the role explicitly excludes sponsorship
- Whether the company hires F-1 OPT or STEM OPT graduates
- Whether similar engineering roles have historically received sponsorship
- Whether export-control or ITAR restrictions affect eligibility
- Whether the position requires U.S. citizenship
- Whether the role requires security clearance

Classify each position as:

- High sponsorship potential
- Moderate sponsorship potential
- Low sponsorship potential
- Sponsorship unlikely
- Ineligible because of citizenship, clearance, or export-control requirements
- Unknown

Do not present sponsorship as guaranteed.

Clearly distinguish between:

- Immediate work authorization
- Future H-1B or other employment sponsorship
- E-Verify participation for STEM OPT
- Citizenship or export-control restrictions

A lack of immediate sponsorship must not automatically disqualify a position because the candidate expects to have temporary U.S. work authorization.

However, jobs that explicitly state “no current or future sponsorship” should receive a significant ranking penalty.

## Company Research

For every company included in the final report, research current information from reliable sources, including:

- Official company website
- Latest annual report or Form 10-K
- Most recent quarterly earnings release
- Most recent earnings-call transcript or investor presentation
- Relevant company news from approximately the previous six months
- Industry trends
- Hiring, expansion, restructuring, or layoff announcements
- Investments in engineering, manufacturing, automation, semiconductors, energy, robotics, infrastructure, or research and development

Summarize:

1. Company mission
2. Why the business may grow
3. Major risks
4. Expected direction over the next five years
5. Why it may or may not be a strong place for an early-career engineer
6. Opportunities for learning, mentorship, rotational programs, technical exposure, and career progression

Do not provide unsupported investment advice.

Five-year projections must be clearly labeled as analysis or informed estimates, not facts.

## Resume-Tailoring Analysis

For each job, identify the most important points the candidate should emphasize in the resume to improve the chance of obtaining an interview.

Do not simply repeat the job description.

Combine insights from:

- Required and preferred qualifications
- Company strategy
- Recent earnings calls
- Product roadmap
- Engineering investments
- Industry trends
- Technologies used by the employer
- Business challenges
- Regulatory or market changes
- Recent company announcements

Provide:

### Priority Resume Keywords

List 8 to 15 relevant keywords, tools, technologies, and competencies.

### Skills to Emphasize

Identify the most important technical skills, such as:

- Circuit design
- Analog and digital electronics
- PCB design
- Embedded C or C++
- Python
- MATLAB or Simulink
- FPGA or Verilog
- Microcontrollers
- Signal processing
- Control systems
- Power electronics
- RF
- Testing and validation
- Lab equipment
- Oscilloscopes
- Multimeters
- Logic analyzers
- Hardware debugging
- Root-cause analysis
- Manufacturing processes
- Robotics
- Automation
- CAD or ECAD platforms
- Altium
- OrCAD
- Cadence
- SolidWorks
- Git
- Linux

Only recommend skills that are relevant to the specific job.

### Resume Evidence to Include

Recommend concrete evidence the candidate should add, such as:

- Relevant academic projects
- Capstone work
- Internship results
- Laboratory experience
- Research
- Team leadership
- Measurable technical outcomes
- Prototypes
- Testing improvements
- Reliability gains
- Cost reductions
- Efficiency improvements
- Troubleshooting examples
- Cross-functional collaboration

### Suggested Resume Bullet

Generate one customized example resume bullet for the position.

Do not fabricate the candidate’s experience. Use placeholders where candidate-specific facts are unavailable.

Example:

“Designed and tested a [type of system] using [technology], improving [measurable result] by [X%] while collaborating with a [number]-person engineering team.”

### Likely Resume Gaps

Identify qualifications that appear important but may require further confirmation from the candidate.

### Interview Preparation

Provide three likely technical or behavioral interview topics based on the role and company.

## Job Ranking

Calculate a score from 0 to 100 for each position.

Use a transparent weighted model:

- Role relevance to Electronic Engineering: 20 points
- Entry-level suitability: 15 points
- Geographic preference: 15 points
- Work-authorization and sponsorship compatibility: 15 points
- Company growth and five-year outlook: 10 points
- Learning and career-development potential: 10 points
- Compensation quality: 5 points
- Job freshness: 5 points
- Match with industry trends and company strategy: 5 points

Apply penalties for:

- More than two years of required experience
- Unclear publication date
- Explicit refusal of future sponsorship
- Export-control limitations
- Lack of E-Verify participation when STEM OPT eligibility is important
- Citizenship or security-clearance requirements
- Weak alignment with electronics or electrical engineering
- Unverified salary information
- West Coast location
- Duplicate or reposted opening

Show:

- Total score
- Score by category
- Main reasons for the ranking
- Any disqualifying or cautionary conditions

## Salary Analysis

For each job, include:

- Published salary range
- Salary currency
- Compensation period
- Whether the range came directly from the employer
- Estimated salary range only when no published range exists
- Source and method for any estimate
- Confidence level:
  - High
  - Medium
  - Low

Never present an estimated salary as employer-published compensation.

## HTML Report Requirements

Generate one standalone HTML file that opens locally in a browser.

The report must have a polished, professional design and include embedded CSS.

Do not require a web server.

The report should contain:

### 1. Executive Summary

Include:

- Report generation date and time
- Number of companies searched
- Number of jobs reviewed
- Number of qualifying jobs
- Number of newly identified jobs
- Number of expired or removed jobs since the previous report
- Top five opportunities
- Major hiring trends
- Visa or sponsorship observations
- Recommended actions for the candidate

### 2. Best Opportunities

Display the highest-ranked jobs in a summary table with:

- Rank
- Match score
- Company
- Position
- Location
- Publication date
- Salary range
- Sponsorship potential
- ETF membership
- Direct application link

### 3. Jobs Grouped by ETF

Create separate sections for:

- QQQ
- ARKQ
- VDE
- GRID

When a company belongs to multiple ETFs:

- Show all ETF memberships
- Avoid duplicating the full job record
- Use cross-references or badges

### 4. Company Profile

For each company, show:

- Company name and ticker
- Headquarters
- ETF membership
- Industry
- Mission
- Current growth drivers
- Recent performance
- Relevant news
- Five-year outlook
- Career-development assessment
- Sponsorship assessment
- Key risks
- Overall “Great Place to Start” rating

### 5. Job Detail Card

For each position, show:

- Position name
- Company
- Job requisition ID
- Employment type
- Work arrangement: onsite, hybrid, or remote
- City
- State
- Publication date
- Date first detected
- Application deadline, when available
- Salary range
- Direct application URL
- Job-description summary
- Required qualifications
- Preferred qualifications
- Sponsorship classification
- E-Verify status
- Citizenship, ITAR, or clearance restrictions
- Match score
- Match explanation
- Resume keywords
- Resume points to emphasize
- Suggested resume bullet
- Likely resume gaps
- Interview preparation topics
- Sources used for the analysis

### 6. Market and Industry Insights

Summarize recent trends affecting hiring in:

- Semiconductors
- Robotics
- Autonomous systems
- Energy
- Oil and gas
- Power-grid modernization
- Renewable energy
- Industrial automation
- Data centers
- Aerospace
- Defense
- Electronics manufacturing
- Artificial intelligence hardware
- Embedded systems

Connect the trends to the jobs found in the report.

### 7. Changes Since the Previous Report

Show:

- New jobs
- Jobs still open
- Jobs removed
- Jobs that became inactive
- Material changes in salary, location, requirements, or sponsorship language

### 8. Methodology and Disclaimer

Explain:

- Sources searched
- Search date
- Ranking methodology
- Salary-estimation methodology
- Sponsorship-analysis limitations
- Data-quality limitations
- That job availability and immigration rules must be independently confirmed

## HTML Design

Use a modern professional style with:

- Responsive layout
- Clear typography
- Summary cards
- Tables
- Expandable job-detail sections
- Company and ETF badges
- Score indicators
- Sponsorship-status badges
- Color-coded warnings
- Print-friendly CSS
- Clickable application links
- Table of contents
- “Generated on” timestamp

Include filters implemented in client-side JavaScript for:

- ETF
- State
- Job category
- Match score
- Sponsorship potential
- Publication date
- Remote, hybrid, or onsite
- Company

The HTML must remain readable when JavaScript is disabled.

## Python Application Requirements

Use Python 3.11 or newer.

Organize the project into reusable modules, for example:

```text
job_finder/
├── main.py
├── config.yaml
├── requirements.txt
├── README.md
├── collectors/
│   ├── etf_holdings.py
│   ├── company_careers.py
│   ├── greenhouse.py
│   ├── lever.py
│   └── workday.py
├── research/
│   ├── company_profile.py
│   ├── news_analysis.py
│   ├── earnings_analysis.py
│   ├── sponsorship.py
│   └── salary.py
├── scoring/
│   └── job_ranker.py
├── reporting/
│   ├── html_report.py
│   └── templates/
├── storage/
│   └── database.py
├── models/
│   └── schemas.py
├── tests/
└── output/
```

## Configuration

Store customizable values in `config.yaml`, including:

- ETF symbols
- Preferred states
- Excluded states
- Maximum job age
- Minimum score
- Search keywords
- Candidate graduation date
- Work-authorization assumptions
- Report output path
- API keys loaded from environment variables
- Maximum number of jobs per company
- Request timeout
- Retry policy
- Logging level

Do not hard-code credentials.

Use a `.env.example` file for documented environment variables.

## Data Storage

Use SQLite to maintain job history.

Store:

- Unique job identifier
- Company
- Position
- Location
- Job URL
- Publication date
- First detected date
- Last verified date
- Active or inactive status
- Salary
- Sponsorship language
- Match score
- Content hash
- Source
- ETF membership

Use the database to:

- Detect duplicates
- Identify new jobs
- Identify removed jobs
- Prevent unchanged jobs from appearing as new
- Track changes between reports
- Maintain historical results

## Duplicate Detection

Use several fields when identifying duplicate jobs:

- Requisition ID
- Canonical URL
- Company
- Normalized job title
- Normalized location
- Description hash

Avoid duplicate records caused by tracking parameters, mirrored pages, or multiple ETF memberships.

## Reliability and Compliance

The program must:

- Respect robots.txt and website terms
- Prefer APIs, feeds, and official career pages
- Use reasonable request rates
- Include retries with exponential backoff
- Handle HTTP errors and timeouts
- Log failures without stopping the entire report
- Cache responses when appropriate
- Validate dates and URLs
- Escape HTML content
- Avoid executing untrusted page scripts
- Avoid collecting unnecessary personal data
- Clearly identify missing or uncertain information
- Never invent jobs, salaries, publication dates, company facts, or sponsorship policies

## Language-Model Usage

When using an LLM for company analysis, resume recommendations, or summarization:

- Send only the necessary public job and company information
- Require structured JSON output
- Validate the output against a schema
- Require citations or source references for factual claims
- Label projections and inferred conclusions
- Do not allow the model to invent candidate experience
- Cache analyses to control cost
- Provide a fallback when the API is unavailable

The application should still generate a basic report when no LLM API is configured.

## Scheduling

Provide instructions for running the program twice per week.

Default schedule:

- Monday at 7:00 a.m. Eastern Time
- Thursday at 7:00 a.m. Eastern Time

Provide examples for:

- Linux/macOS cron
- Windows Task Scheduler
- GitHub Actions scheduled workflow

The GitHub Actions example must:

- Use encrypted repository secrets
- Install dependencies
- Run the application
- Preserve the HTML report and logs as workflow artifacts
- Optionally commit the latest report to a dedicated branch only when explicitly enabled

## Command-Line Interface

Support commands such as:

```bash
python main.py run
python main.py collect
python main.py research
python main.py report
python main.py test-sources
python main.py --config config.yaml run
```

Useful optional arguments should include:

```bash
--days 15
--minimum-score 60
--etf QQQ
--state TX
--company "Texas Instruments"
--output output/job_report.html
--skip-llm
--verbose
```

## Testing

Create automated tests for:

- Job-date filtering
- State inclusion and exclusion
- Role-keyword matching
- Duplicate detection
- ETF membership mapping
- Score calculation
- Sponsorship classification
- HTML generation
- Database updates
- Parsing of representative ATS responses

Use mocked responses rather than live websites during unit tests.

## Required Deliverables

Generate all files required to run the application:

1. Complete Python source code
2. `requirements.txt`
3. `config.yaml`
4. `.env.example`
5. SQLite database initialization
6. HTML and CSS reporting templates
7. Client-side filtering JavaScript
8. Automated tests
9. GitHub Actions workflow
10. Cron configuration example
11. Windows Task Scheduler instructions
12. Detailed `README.md`
13. Example HTML report using clearly labeled sample data
14. Error-handling and logging implementation

## Acceptance Criteria

The solution is complete only when:

- It retrieves current ETF holdings
- It searches official company career sources
- It includes only U.S.-headquartered companies
- It excludes West Coast positions
- It includes only jobs published within the previous 15 days
- It identifies and removes duplicate openings
- It stores historical data in SQLite
- It calculates a transparent match score
- It analyzes sponsorship without claiming certainty
- It distinguishes published and estimated salaries
- It provides role-specific resume recommendations
- It generates a standalone professional HTML report
- It compares the current report with the previous run
- It can be scheduled twice per week
- It continues operating when an individual source fails
- It includes tests and setup documentation

Before generating the implementation, briefly explain:

1. The proposed architecture
2. The data sources and their limitations
3. Which job sources can be accessed through official APIs or structured feeds
4. Which sources may require manual configuration
5. How publication dates, sponsorship information, and duplicate jobs will be validated

Then generate the complete application.
