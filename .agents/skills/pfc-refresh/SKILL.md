---
name: pfc-refresh
description: Fetch now what the web page cannot read from the repo — the calendar and starred email — then render Trello. Use when the home page's Refresh button sends "/pfc-refresh", or the user says "refresh", "refresh everything", "refresh the page", "refresh the calendar", or "pull in my email".
---

# Refresh

Every page load already reads the repo's current files. The calendar, starred email and the Trello board are outside the repo and need a live Claude session, because that is where the connectors are. The optional daily sync runs these each morning; this runs them now. The `Refresh` button at the top of the web home page sends it.

Ask nothing: the user pressed a button and is waiting for the page.

## Steps

1. **Calendar and Trello.** Run `/pfc-render-trello` in full. It writes `data/calendar-cache.json`, logs the calendar-derived habits and renders the board. Without Trello credentials, run only its calendar steps; without the Calendar connector, skip them.
2. **Starred email.** Run `/pfc-email-triage` Step 0 only, both directions. Commit the files it changed, by explicit path, with its own message, then push. Nothing changed means no commit.
3. If step 2 made or completed a task, render Trello once more: `python3 automations/scripts/trello_render.py`.
4. Print one line: `🟢 Refreshed: calendar fetched, N task(s) from email, Trello rendered`. Use 🟡 and name the reason for a part that failed or is not connected; the other parts still run.

Health data is not fetched here: it has its own schedule, and the Body first band says when it last changed.

Never `git add -A`, because the user may be editing at the same time. Never run the rest of `/pfc-email-triage`: no archiving and no drafts.
