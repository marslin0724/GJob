# Google Careers Job Watcher

Watches a Google Careers search and posts added and removed jobs to a Discord channel.
It runs on GitHub Actions every 30 minutes, so you don't need your own machine.

## Setup (about 5 minutes)

1. **Make your own copy of this repo.** Click **Use this template** → **Create a new repository**
   (private is fine). If there's no template button, fork the repo instead. Scheduled workflows are
   off by default in forks, so open the **Actions** tab and enable them.

2. **Create a Discord webhook.** In Discord: Channel settings → Integrations → Webhooks →
   New Webhook → Copy Webhook URL.

3. **Add the webhook as a secret.** In your repo: Settings → Secrets and variables → Actions →
   **Secrets** tab → New repository secret
   - Name: `DISCORD_WEBHOOK_URL`
   - Value: the URL from step 2

4. **Set your search.**
   1. Open the [Google Careers site](https://www.google.com/about/careers/applications/jobs/results)
      and apply any filters you want: keywords, locations, experience level, remote, degree, and so on.
      You can pick more than one value for a filter.
   2. Copy the URL from the browser's address bar.
   3. Back on the **Secrets and variables → Actions** page, open the **Variables** tab → New repository variable
      - Name: `JOB_SEARCH_URL`
      - Value: the URL you copied

   If you don't set it, the default is `"software engineer"` in Taiwan at the `MID` level.

5. **Run it once.** Actions tab → **Watch Google Careers** → **Run workflow**.
   The first run only saves a baseline. Later runs post changes to Discord.

## How it works

- `job.py` fetches all result pages, compares them with `google_jobs_state.json`, and posts the differences.
- After each run, the workflow commits `google_jobs_state.json` and `job_history.csv` (job count per run) back to the repo.
- To change how often it runs, edit the `cron` line in `.github/workflows/watch.yml`.
  On a private repo, every 30 minutes uses roughly 1,500 of the 2,000 free Actions minutes per month.

## Notes

- GitHub can delay scheduled runs, sometimes by 10–30 minutes at busy times.
- If you change the search, the next run reports the difference between the old and new results.
  To avoid that, delete `google_jobs_state.json` from the repo first.
- GitHub pauses scheduled workflows after 60 days without repository activity. If that happens, re-enable the workflow on the Actions tab.

## Run locally (optional)

```bash
pip install -r requirements.txt
DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..." python3 job.py
```
