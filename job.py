#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Careers job watcher.

Runs once per invocation (GitHub Actions calls it on a schedule):
fetches the search results, compares them with the previous run,
and sends added / removed jobs to Discord.
"""

import os
import re
import html
import json
import time
import logging
import urllib.parse
from pathlib import Path

import requests

# ------------------------- Settings -------------------------
# All file paths are anchored to the script directory.
BASE_DIR = Path(__file__).resolve().parent
BASE_URL = "https://www.google.com/about/careers/applications/jobs/results"

# The search is the URL of a Google Careers results page with any filters
# applied (GitHub repository variable JOB_SEARCH_URL); empty or unset uses the default.
DEFAULT_SEARCH_URL = f'{BASE_URL}?q="software engineer"&location=Taiwan&target_level=MID'
SEARCH_URL = os.environ.get("JOB_SEARCH_URL") or DEFAULT_SEARCH_URL


def parse_search_params(url: str) -> list:
    """Return the URL's filters as (key, value) pairs; repeated keys such as
    several locations are kept. The page parameter is dropped."""
    parsed = urllib.parse.urlparse(url.strip())
    if not parsed.netloc.endswith("google.com") or not parsed.path.rstrip("/").endswith("/jobs/results"):
        raise SystemExit(f"JOB_SEARCH_URL must be a Google Careers results URL ({BASE_URL}?...), got: {url}")
    return [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query) if k != "page"]


SEARCH_PARAMS = parse_search_params(SEARCH_URL)

# Discord webhook comes from a secret; empty means console output only.
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
DISCORD_MESSAGE_LIMIT = 2000                   # Discord per-message length limit

STATE_FILE = BASE_DIR / "google_jobs_state.json"   # jobs seen on the previous run
HISTORY_FILE = BASE_DIR / "job_history.csv"        # job count per run, for trend charts
REQUEST_TIMEOUT = 20
MAX_PAGES = 20                                 # safety cap against infinite paging
ANNOUNCE_ON_FIRST_RUN = False                  # list every job as "added" on the first run

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

# Each job card has a "Learn more about {title}" link that also contains the job ID.
JOB_PATTERN = re.compile(
    r'<a[^>]*href="jobs/results/(\d+)-[^"]*"[^>]*aria-label="Learn more about ([^"]+)"'
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("google_jobs_watcher")


def fetch_page(page: int) -> str:
    params = SEARCH_PARAMS + [("page", str(page))]
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.text


def fetch_all_jobs() -> dict:
    """Return {job_id: job_title} across all result pages."""
    jobs = {}
    for page in range(1, MAX_PAGES + 1):
        try:
            body = fetch_page(page)
        except requests.RequestException as e:
            log.warning("Failed to fetch page %d: %s", page, e)
            break

        matches = JOB_PATTERN.findall(body)
        if not matches:
            break

        new_on_this_page = 0
        for job_id, raw_title in matches:
            if job_id not in jobs:
                jobs[job_id] = html.unescape(raw_title)
                new_on_this_page += 1

        # No new job IDs on this page means we've reached the end.
        if new_on_this_page == 0:
            break

    return jobs


def job_url(job_id: str, title: str) -> str:
    """Build the same job URL the results page uses: title slug plus search filters."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return f"{BASE_URL}/{job_id}-{slug}?{urllib.parse.urlencode(SEARCH_PARAMS)}"


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log.warning("State file is corrupted; starting from empty")
    return {}


def save_state(jobs: dict) -> None:
    STATE_FILE.write_text(
        json.dumps(jobs, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def record_history(count: int) -> None:
    is_new_file = not HISTORY_FILE.exists()
    with HISTORY_FILE.open("a", encoding="utf-8") as f:
        if is_new_file:
            f.write("timestamp,count\n")
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{count}\n")


def notify_discord(content: str) -> None:
    if not DISCORD_WEBHOOK_URL:
        log.warning("DISCORD_WEBHOOK_URL is not set; skipping Discord notification")
        return

    # Split by line when the message exceeds Discord's limit.
    chunks, current = [], ""
    for line in content.splitlines(keepends=True):
        if len(current) + len(line) > DISCORD_MESSAGE_LIMIT:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)

    for chunk in chunks:
        try:
            resp = requests.post(
                DISCORD_WEBHOOK_URL,
                json={"content": chunk},
                timeout=REQUEST_TIMEOUT,
            )
            resp.raise_for_status()
        except requests.RequestException as e:
            log.warning("Failed to send Discord notification: %s", e)


def diff_and_report(old_jobs: dict, new_jobs: dict, is_first_run: bool) -> None:
    added_ids = new_jobs.keys() - old_jobs.keys()
    removed_ids = old_jobs.keys() - new_jobs.keys()

    if is_first_run and not ANNOUNCE_ON_FIRST_RUN:
        log.info("First run: saved a baseline of %d jobs (no added/removed report)", len(new_jobs))
        return

    if not added_ids and not removed_ids:
        log.info("No changes (%d jobs)", len(new_jobs))
        return

    lines = []

    if added_ids:
        lines.append("=== Added jobs ===")
        for job_id in added_ids:
            title = new_jobs[job_id]
            lines.append(f"- name: {title}")
            lines.append(f"  url : {job_url(job_id, title)}")

    if removed_ids:
        lines.append("=== Removed jobs ===")
        for job_id in removed_ids:
            lines.append(f"- name: {old_jobs[job_id]}")

    message = "\n".join(lines)
    print(f"\n{message}\n")
    notify_discord(message)


def run_once() -> None:
    old_jobs = load_state()
    is_first_run = not STATE_FILE.exists()

    new_jobs = fetch_all_jobs()
    if not new_jobs:
        log.warning("No jobs fetched (network issue or page layout change); skipping this run")
        return

    record_history(len(new_jobs))
    diff_and_report(old_jobs, new_jobs, is_first_run)
    save_state(new_jobs)


if __name__ == "__main__":
    log.info("Checking Google Careers: %s", SEARCH_PARAMS)
    run_once()
