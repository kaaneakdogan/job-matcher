# AI Job Matching Pipeline

An automated job matching system built with the **Anthropic Claude API** for nonprofit workforce development contexts. Matches job seekers to open roles using a multi-stage AI pipeline with preprocessing layers to optimize cost and accuracy.

I built the architecture for this agent through Make.com first. There, I engineered pre-processing layers to make the agent more efficient. Through pre-processing layers for applicant and job data, I managed to achieve 55% increase in throughput with only 10% increase in cost. I then rebuilt the architecture I made in Make.com in Python.

## What it does

1. **Scrapes job listings** from LinkedIn via Apify (or uses a CSV of your own jobs)
2. **Preprocesses applicant profiles** — Claude Haiku summarizes each applicant into a compact profile
3. **Preprocesses job listings** — Claude Haiku extracts key requirements from each posting
4. **Runs the matching agent** — Claude Sonnet matches each applicant to their top 3 jobs with scores and rationale, plus a Coursera course recommendation

Final output: `data/email_list.csv` — one row per applicant, ready for personalized email outreach.

## Architecture

```
data/applicants.csv  ──► PATH 2: Haiku preprocess ──► data/applicants_processed.csv ─┐
                                                                                        ▼
data/jobs_raw.csv    ──► PATH 3: Haiku preprocess ──► data/jobs_processed.csv   ──► PATH 4: Sonnet match ──► data/email_list.csv
        ▲
PATH 1: Apify scrape (optional)
```

**Cost optimization:** Two preprocessing layers reduce the token load on the matching agent, keeping PATH 4 (the most expensive step) as lean as possible. Haiku handles simple extraction; Sonnet handles judgment.

## Setup

```bash
# 1. Clone and enter the project
git clone https://github.com/kaaneakdogan/job-matcher
cd job-matcher

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set up your API key
cp .env.example .env
# Open .env and paste your Anthropic API key

# 4. Run the pipeline
python main.py --skip-scrape   # uses sample jobs in data/jobs_raw.csv
```

## Running options

```bash
# Full pipeline (requires Apify API key in .env)
python main.py

# Skip Apify scrape — use your own data/jobs_raw.csv
python main.py --skip-scrape

# Skip all preprocessing — jump straight to matching (uses existing *_processed.csv)
python main.py --skip-scrape --skip-preprocess
```

## Data format

All applicant data in this repository is synthetic: They are fictional profiles created for demonstration purposes only.

**Input — `data/applicants.csv`** (required columns):
- `name`, `email`, `skills`, `years_experience`, `education`, `career_goal`
- Any additional columns are passed to the preprocessing agent

**Input — `data/jobs_raw.csv`** (required columns):
- `title`, `company`, `location`, `description`

**Output — `data/email_list.csv`**:
- `name`, `email`, `top_job_1/2/3`, `company_1/2/3`, `score_1/2/3`, `reason_1`, `course`, `course_reason`

## Models used

| Path | Model | Why |
|------|-------|-----|
| Applicant preprocessing | claude-haiku-4-5 | Simple summarization — cheapest model |
| Job preprocessing | claude-haiku-4-5 | Simple extraction — cheapest model |
| Matching agent | claude-sonnet-4-6 | Judgment + web search — needs stronger model |

## Built with
- [Anthropic Python SDK]
- [Pandas]
- [Apify Client] (optional)
