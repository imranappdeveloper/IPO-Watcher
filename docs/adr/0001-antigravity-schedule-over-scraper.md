---
status: accepted
---

# Use Antigravity Scheduled Automation Over a Custom Scraper

We run the daily IPO check as an Antigravity scheduled automation (`builtin: schedule`) that cross-checks multiple public trackers via live web search rather than a headless `launchd`/Python scraper.

## Considered Options

- **Antigravity Scheduled Automation + live web search:** No brittle HTML selectors to break when InvestorGain, IPOWatch, or Chittorgarh change markup, and naturally summarizes conflicting figures into a range. Requires the Mac and Antigravity to be running at 4:00 PM IST.
- **macOS `launchd` / `crontab` + Python scraper:** Runs even when Antigravity is closed, but couples directly to third-party DOM layouts and anti-bot checks, adding ongoing maintenance.

## Consequences

- If the Mac is asleep or Antigravity is closed at 4:00 PM IST, that day's run will not fire on time.
- GMP remains an unofficial estimate; cross-checking three trackers reduces single-source drift without promising exchange-grade certainty.
