# System Cadences

How and when the productivity system is used. These cadences keep you grounded, focused, and moving forward.

## Daily — the evening spine

The daily loop is one ritual: the evening check-in. It closes out today and pre-commits tomorrow, so there's no separate morning ritual to remember.

| Activity | When | What happens |
|---|---|---|
| Evening check-in | End of day | Run `/pfc-evening-checkin`: rate/log today (energy, focus, mood → derived rating), log supplements, walk the habit tracker, answer the one review up now (at most 3 rows), trickle Current Focus into view, then look at tomorrow's task menu. |
| The one review | → part of evening check-in, or on any surface | The review up now, as a form of at most 3 rows. See "Rolling Reviews" below. |
| Current Focus trickle | → part of evening check-in | Read-only display of Foundations + 🟢 Pursuits with landings — keeps long-running interests (e.g. an instrument, a language) in perception before tomorrow's task menu. Manage via `/pfc-focus`. |
| Tomorrow's task menu | → part of evening check-in | Shows up to 5 ranked tasks and 3 from the back burner; choosing one tonight is optional. |
| Habit logging | Throughout day | Log daily habit completions as they happen. |
| Insight capture | Throughout day | Capture observations / noticings via `/pfc-add-insight`. Lower bar than findings. |
| Web home page (optional) | Any time | With the local web UI installed ([`install/web-ui.md`](install/web-ui.md)), `http://127.0.0.1:4323/` runs the same daily loop with buttons: the rating card while the day is unrated, habit Log buttons, today's task menu (tomorrow's from 6 PM on), and the one review up now. Its writes land in the same files the check-in reads, so a day rated, a habit logged, or a task chosen for tomorrow on the page are not asked again in the check-in. |
| reMarkable pages (optional) | Every 10 minutes (server timer `pfc-remarkable-sync`) | With a reMarkable set up ([`remarkable.md`](remarkable.md)), `remarkable_sync.py` reads new ink on the tablet pages (Claude only when a page has ink), saves ratings, ticks and area lights through `web_write.py`, sends notes to Trello's 📥 Inbox for `/pfc-trello-inbox`, applies a filled review form, and redraws the pages from `home_data`. |
| Daily sync (optional) | Each morning from 5:00 AM, hourly until one clean run (Mac launch agent `com.pfc.daily-sync`, on with `PFC_DAILY_SYNC=1`) | `scripts/daily-sync.sh` pulls Trello ticks into the repo, turns starred emails into tasks, refreshes `data/calendar-cache.json`, logs calendar-derived habits, saves the day's task menu, then commits and pushes. The web home page footer shows its last run, and a failed or stale run is listed under What needs you ([`install/daily-sync.md`](install/daily-sync.md)). |
| Trello write-backs | Every Trello sync (the daily sync, `/pfc-sync-trello`, every render) | Ticked tasks and habits land in the repo; the `🦸 Body first` rating card saves the day once each list has one tick; an archived `🍽️ Pick from these` card hides that task for the day ([`trello-dashboard.md`](trello-dashboard.md)). |
| Unattended Trello inbox (optional) | Every 10 minutes (server timer `pfc-trello-inbox`, on with `PFC_TRELLO_INBOX=1`) | `scripts/trello-inbox-auto.sh` runs `/pfc-trello-inbox unattended`: every clear card is carried out and deleted, and an unclear one is renamed `❓ <title>` to wait for an interactive run. |
| AI News (optional) | Daily, 5:30 AM (server timer `pfc-ai-news`) | `ai_news.py` checks the blogs in `config/ai_news.yaml`, keeps the posts that fit your criteria as reMarkable EPUBs and private podcast episodes, and logs each in `data/ai-news.ndjson` ([`ai-news.md`](ai-news.md)). |
| Open-day plan | The evening before, or on demand | When tomorrow is a weekend / holiday / PTO day with under ~2 h of hard commitments, the evening check-in offers `/pfc-plan-open-day`. It lays the whole day out as a chain of calendar blocks — each anchored to the one before it — sized against real free hours, and replaces that day's menu rather than sitting beside it. |

## Rolling Reviews

The old weekly, monthly, and quarterly ritual check-ins are gone. Their work is a **rolling ledger** (`data/review-ledger.ndjson`), and every surface (the evening check-in, `/pfc-review`, the web home page, `/review`, Trello, TRMNL, the reMarkable) shows the same **one review up now**, as a form of at most 3 rows picked by `automations/scripts/review_forms.py`. No surface says how many are due or how late one is; `/pfc-usage-audit` reads that.

**The four big reviews** come ahead of everything else while their window is open, one part at a time. A part left unanswered waits for the next window.

| Review | Window | Parts |
|---|---|---|
| Weekly | Sunday and Monday | One thing that is not moving |
| Monthly | 4th to 8th | Life areas; visions |
| Quarterly | 9th to 15th of January, April, July, October | Focus re-pick; vision brainstorm; strengths |
| Yearly | January 16 to February 5 | Looking back; values; life areas; visions; the year ahead |

**The small ones** fill the rest of the time, never-done first, then the tiers taking turns: stale tasks, project values, habits (every 2 weeks: a habit green 4 weeks running is offered its next step), house areas, insights, findings, revive outcomes.

**The agent does these from the data** (`/pfc-review agent-run`, the daily sync's last step, or one before each `/pfc-review` when the daily sync is off): tasks missing an area, the day-rating peek, hypotheses, trend analysis, the usage audit. One of them shows up only when it leaves a sentence that needs you.

## Quarterly

| Activity | When | What happens |
|---|---|---|
| Current Focus re-pick | Quarterly review, part 1 | Run `/pfc-focus` (re-pick), the deliberate swap: for each 🎯 Active Pursuit keep, park, retire, or graduate to a 🧱 Foundation (the light is the average of its vehicles, never hand-set); confirm foundations; build or refresh each pursuit's **landing** anchor-first against the calendar + `0-me/schedule-patterns.md`; bump the `quarter` tag. End with one pursuit per slot (`config/focus.yaml`). |
| Vision brainstorm | Quarterly review, part 2 | Run `/pfc-vision-brainstorm`: dump what you want; triage into visions / projects / focuses / habits. |
| Strengths update | Quarterly | Refresh the strengths/profile picture if new assessments or shifts. |
| Trend analysis | Quarterly | Deeper day-tracking trend pass (also runs monthly + yearly). |

## Yearly

| Activity | When | What happens |
|---|---|---|
| Yearly check-in | January 16 to February 5 | Five short parts, one at a time on every surface; after the last one `/pfc-yearly-checkin` writes the year's note. It can also run in one sitting. |
| Values review | → part of yearly check-in | Re-read values list. Still accurate? Reorder if priorities have shifted. |
| Area statements review | → part of yearly check-in | Re-read each area statement. Revise any that no longer resonate. Update the year tag. |
| Questions review | → part of yearly check-in | Revisit the questions list. Remove answered ones, add new ones. |
| Vision brainstorm refresh | → part of yearly check-in | 5-minute brainstorm session. Add new items. Move accomplished items to Done. |
| Personality & psychology review | → part of yearly check-in | Re-read `0-me/personality.md` + `0-me/core-psychology.md`. Update anything that no longer reflects current self-understanding. |
| Trend analysis | → part of yearly check-in | Analyze day tracking data for patterns over the past year. Cross-reference with your wearable, habits, and check-in data. Also runs on its monthly cadence as the `trend-analysis` rolling-review item (`/pfc-analyze-trends`). |

## ADHD-Aware Design

- **Stale task triage prevents guilt spirals.** Tasks that sit too long become anxiety triggers. Better to eliminate or re-scope them.
- **Project breakdown reduces overwhelm.** When a project feels too big, break it into the smallest possible next actions.
- **Task breakdown on request.** Any time a task feels daunting, ask Claude to break it into 15-minute chunks.
- **Daily focus limits scope.** Only 3 tasks per day keeps the system from becoming a source of stress.
- **Flexible cadences.** These are guidelines, not obligations. Skipping an evening check-in or letting a review sit is fine — the ledger just re-surfaces it on cadence, and the system is here to help, not to judge.
