"""
Job Matching Pipeline — CSV + Claude API version
=================================================
Mirrors the Make.com architecture from the screenshot:

  PATH 1: Scrape jobs via Apify  →  data/jobs_raw.csv
           (or skip: put your own jobs in data/jobs_raw.csv manually)

  PATH 2: Preprocess applicants with Claude Haiku  →  data/applicants_processed.csv
           Input:  data/applicants.csv  (your 20-row synthetic dataset)

  PATH 3: Preprocess jobs with Claude Haiku  →  data/jobs_processed.csv
           Input:  data/jobs_raw.csv

  PATH 4: Match each applicant to top 3 jobs + 1 Coursera course  →  data/email_list.csv
           Uses Claude Sonnet with web search tool

Usage:
  python main.py                     # run full pipeline
  python main.py --skip-scrape       # skip Apify, use existing jobs_raw.csv
"""

import os
import sys
import time
import json
import argparse
import pandas as pd
from dotenv import load_dotenv
import anthropic

load_dotenv()

# ── Clients ───────────────────────────────────────────────────────────────────

claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# ── File paths ────────────────────────────────────────────────────────────────

APPLICANTS_RAW       = "data/applicants.csv"           # your input — do not overwrite
APPLICANTS_PROCESSED = "data/applicants_processed.csv" # PATH 2 output
JOBS_RAW             = "data/jobs_raw.csv"             # PATH 1 output (or your own)
JOBS_PROCESSED       = "data/jobs_processed.csv"       # PATH 3 output
EMAIL_LIST           = "data/email_list.csv"           # PATH 4 output — final deliverable


# ── PATH 1: Scrape jobs via Apify ─────────────────────────────────────────────

def scrape_jobs():
    """
    Pulls LinkedIn job listings via Apify and saves to jobs_raw.csv.
    Mirrors: Google Sheets (clear) → Apify (get dataset) → Google Sheets (add row)

    Skip this path by passing --skip-scrape and putting your own
    jobs in data/jobs_raw.csv (columns: title, company, location, description, url)
    """
    try:
        from apify_client import ApifyClient
    except ImportError:
        print("  ⚠ apify-client not installed. Run: pip install apify-client")
        print("  → Skipping scrape. Add jobs manually to data/jobs_raw.csv")
        return

    api_key = os.environ.get("APIFY_API_KEY")
    if not api_key:
        print("  ⚠ APIFY_API_KEY not set in .env — skipping scrape.")
        return

    print("PATH 1: Scraping jobs from LinkedIn via Apify...")
    apify = ApifyClient(api_key)

    run = apify.actor("curious_coder/linkedin-jobs-scraper").call(run_input={
        "searchKeywords": "nonprofit program manager",
        "location": "United States",
        "maxResults": 50,
    })

    rows = []
    for item in apify.dataset(run["defaultDatasetId"]).iterate_items():
        rows.append({
            "title":       item.get("title", ""),
            "company":     item.get("company", ""),
            "location":    item.get("location", ""),
            "description": item.get("description", "")[:800],  # cap length
            "url":         item.get("url", ""),
        })

    df = pd.DataFrame(rows)
    df.to_csv(JOBS_RAW, index=False)
    print(f"  → Saved {len(df)} jobs to {JOBS_RAW}")


# ── PATH 2: Preprocess applicant data ─────────────────────────────────────────

def preprocess_applicants():
    """
    Summarizes each applicant into a compact profile string.
    Saves tokens later in PATH 4 by reducing applicant data size.
    Mirrors: Google Sheets (search rows) → Make AI Agent → Google Sheets (update row)

    Uses Haiku (cheapest model) — summaries don't need deep reasoning.
    """
    print("PATH 2: Preprocessing applicant profiles with Claude Haiku...")

    df = pd.read_csv(APPLICANTS_RAW)
    summaries = []

    for i, row in df.iterrows():
        raw_profile = row.to_json()

        response = claude.messages.create(
            model="claude-haiku-4-5",
            max_tokens=250,
            messages=[{
                "role": "user",
                "content": f"""Summarize this job applicant in 3 sentences.
Cover: their background, top 3 skills, and the type of role they're best suited for.
Be specific. Under 150 words.

APPLICANT DATA:
{raw_profile}"""
            }]
        )

        summary = response.content[0].text.strip()
        summaries.append(summary)
        print(f"  → Applicant {i + 1}/{len(df)}: {row.get('name', f'Row {i+1}')}")

    df["summary"] = summaries
    df.to_csv(APPLICANTS_PROCESSED, index=False)
    print(f"  → Saved to {APPLICANTS_PROCESSED}\n")
    return df


# ── PATH 3: Preprocess job data ───────────────────────────────────────────────

def preprocess_jobs():
    """
    Distills each job description into key requirements.
    Reduces tokens passed to the matching agent in PATH 4.
    Mirrors: Clear → Sleep → Google Sheets (search) → Make AI Agent → Update row

    Uses Haiku — simple extraction task.
    """
    print("PATH 3: Preprocessing job listings with Claude Haiku...")

    if not os.path.exists(JOBS_RAW):
        print(f"  ⚠ {JOBS_RAW} not found.")
        print("  → Create it manually or run PATH 1 (Apify scrape) first.")
        sys.exit(1)

    df = pd.read_csv(JOBS_RAW)
    requirements_list = []

    time.sleep(1)  # small buffer — mirrors the Sleep module

    for i, row in df.iterrows():
        response = claude.messages.create(
            model="claude-haiku-4-5",
            max_tokens=150,
            messages=[{
                "role": "user",
                "content": f"""Extract the 5 most important requirements from this job posting.
Return as a plain comma-separated list. No bullets, no numbering.

JOB: {row.get('title', '')} at {row.get('company', '')}
DESCRIPTION: {row.get('description', '')}"""
            }]
        )

        requirements = response.content[0].text.strip()
        requirements_list.append(requirements)
        print(f"  → Job {i + 1}/{len(df)}: {row.get('title', f'Row {i+1}')}")

    df["requirements"] = requirements_list
    df.to_csv(JOBS_PROCESSED, index=False)
    print(f"  → Saved to {JOBS_PROCESSED}\n")
    return df


# ── PATH 4: Match applicants to jobs ──────────────────────────────────────────

def match_applicants_to_jobs(applicants_df, jobs_df):
    """
    Core matching agent. Processes one applicant at a time (Iterator),
    with all jobs bundled as context (Array Aggregator).
    Mirrors: Google Sheets → Iterator → Array Aggregator → Make AI Agent → Email list

    Uses Sonnet (stronger model) for the actual matching judgment.
    Web search tool enabled for Coursera course lookups.
    """
    print("PATH 4: Running matching agent (Claude Sonnet + web search)...")

    # Array Aggregator equivalent — bundle all preprocessed jobs into one string
    job_context = "\n".join([
        f"[JOB {i+1}] {row.get('title', 'N/A')} at {row.get('company', 'N/A')} "
        f"| Location: {row.get('location', 'N/A')} "
        f"| Requirements: {row.get('requirements', 'N/A')}"
        for i, row in jobs_df.iterrows()
    ])

    results = []

    # Iterator equivalent — one applicant at a time
    for i, applicant in applicants_df.iterrows():
        name = applicant.get("name", f"Applicant {i+1}")
        print(f"  → Matching: {name}")

        response = claude.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=600,
            tools=[{
                "type": "web_search_20250305",
                "name": "web_search"
            }],
            messages=[{
                "role": "user",
                "content": f"""You are a nonprofit workforce development specialist.
Match this applicant to their top 3 jobs from the list below.
Then search Coursera for one course that would strengthen their profile.

APPLICANT:
{applicant.get('summary', applicant.to_json())}

AVAILABLE JOBS:
{job_context}

SCORING RUBRIC:
- Skills match (40 pts): Do their skills align with job requirements?
- Experience level (30 pts): Is seniority appropriate?
- Sector fit (30 pts): Does their background suit the organization type?

Respond ONLY in this exact JSON format — no extra text:
{{
  "top_jobs": [
    {{"rank": 1, "title": "...", "company": "...", "score": 0-100, "reason": "one sentence"}},
    {{"rank": 2, "title": "...", "company": "...", "score": 0-100, "reason": "one sentence"}},
    {{"rank": 3, "title": "...", "company": "...", "score": 0-100, "reason": "one sentence"}}
  ],
  "course": "Exact Coursera course name",
  "course_reason": "one sentence on why this course"
}}"""
            }]
        )

        # Extract text blocks only (ignore tool_use blocks)
        raw_text = ""
        for block in response.content:
            if block.type == "text":
                raw_text = block.text.strip()
                break

        # Parse JSON — handle Claude occasionally adding markdown fences
        try:
            clean = raw_text.replace("```json", "").replace("```", "").strip()
            match = json.loads(clean)
        except json.JSONDecodeError:
            print(f"    ⚠ JSON parse error for {name} — logging raw output")
            match = {"top_jobs": [], "course": "Parse error", "course_reason": raw_text[:100]}

        top = match.get("top_jobs", [{}, {}, {}])

        results.append({
            "name":             name,
            "email":            applicant.get("email", ""),
            "top_job_1":        top[0].get("title", "") if len(top) > 0 else "",
            "company_1":        top[0].get("company", "") if len(top) > 0 else "",
            "score_1":          top[0].get("score", "") if len(top) > 0 else "",
            "reason_1":         top[0].get("reason", "") if len(top) > 0 else "",
            "top_job_2":        top[1].get("title", "") if len(top) > 1 else "",
            "company_2":        top[1].get("company", "") if len(top) > 1 else "",
            "score_2":          top[1].get("score", "") if len(top) > 1 else "",
            "top_job_3":        top[2].get("title", "") if len(top) > 2 else "",
            "company_3":        top[2].get("company", "") if len(top) > 2 else "",
            "score_3":          top[2].get("score", "") if len(top) > 2 else "",
            "course":           match.get("course", ""),
            "course_reason":    match.get("course_reason", ""),
        })

    results_df = pd.DataFrame(results)
    results_df.to_csv(EMAIL_LIST, index=False)
    print(f"\n  → Email list saved to {EMAIL_LIST}")
    print(f"  → {len(results_df)} applicants matched.")
    return results_df


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Job Matching Pipeline")
    parser.add_argument(
        "--skip-scrape",
        action="store_true",
        help="Skip Apify scrape (use existing data/jobs_raw.csv)"
    )
    parser.add_argument(
        "--skip-preprocess",
        action="store_true",
        help="Skip preprocessing (use existing *_processed.csv files)"
    )
    args = parser.parse_args()

    print("=" * 55)
    print("  JOB MATCHING PIPELINE — Claude API + CSV")
    print("=" * 55 + "\n")

    # PATH 1
    if not args.skip_scrape:
        scrape_jobs()
    else:
        print("PATH 1: Skipping Apify scrape (--skip-scrape)\n")

    # PATH 2 + 3
    if not args.skip_preprocess:
        applicants_df = preprocess_applicants()
        jobs_df       = preprocess_jobs()
    else:
        print("Skipping preprocessing (--skip-preprocess)\n")
        applicants_df = pd.read_csv(APPLICANTS_PROCESSED)
        jobs_df       = pd.read_csv(JOBS_PROCESSED)

    # PATH 4
    match_applicants_to_jobs(applicants_df, jobs_df)

    print("\n" + "=" * 55)
    print("  DONE. Output: data/email_list.csv")
    print("=" * 55)


if __name__ == "__main__":
    main()
