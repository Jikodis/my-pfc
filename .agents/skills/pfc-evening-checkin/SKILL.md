---
name: pfc-evening-checkin
description: Run the evening check-in workflow. Use when the user says "evening check-in", "end of day", "rate my day", "log my day", or "day review".
---

# Evening Check-in

**The daily spine.** There is no separate morning ritual and no weekly / monthly ritual check-in — this one workflow closes out today (focus review, habits, ratings), answers the one review that is up, and pre-commits tomorrow's plan.

Five jobs, in order:

1. Close today — focus review, project status, habits, ratings.
2. Answer **the one review up now** — at most 3 rows (Step 3c).
3. Write the day record.
4. Refresh the dashboard.
5. Plan tomorrow — Current Focus trickle, then a look at tomorrow's task menu (Step 4d).

**With the optional web UI** ([`docs/install/web-ui.md`](../../../docs/install/web-ui.md)), the home page at `http://127.0.0.1:4323/` does jobs 1, 2 and 5 with buttons: the rating card, the Habits band's Log buttons, the one review, and from 6 PM tomorrow's menu in the Pick from these band. Its writes land in the same files this check-in reads: Step 2 asks only about habits not yet logged, Step 4 finds the day's record the page wrote, and Step 4d shows anything already chosen for tomorrow. When the page already rated the day, skip the rating questions in Step 3 and say so in one line.

---

## Step 0 — Derive the target date (CRITICAL)

The server clock is UTC. After your local evening crosses UTC midnight, the injected `currentDate` in your context is already tomorrow's date. Using it for evening check-in writes records to the WRONG day. Always derive the local date explicitly first:

```bash
TZ="${LOCAL_TZ:-America/Denver}" date '+%Y-%m-%d'
```

**Default:** use that output as `YYYY-MM-DD` in every step below. Do NOT substitute in the `currentDate` from context. Before writing any record, verify the date still matches the TZ-derived value.

**Past-midnight handling (00:00–04:59 local time):** if the local hour is < 5, the user is almost certainly closing out the *prior* calendar day, not the current one. Auto-shift the target date to yesterday and announce it in one line before proceeding (e.g. "Past midnight — targeting the previous day, closing out yesterday."). The user can override by naming today or a specific other date.

```bash
HOUR=$(TZ="${LOCAL_TZ:-America/Denver}" date '+%H')
if [ "$HOUR" -lt 5 ]; then
  TARGET_DATE=$(TZ="${LOCAL_TZ:-America/Denver}" date -d 'yesterday' '+%Y-%m-%d')
else
  TARGET_DATE=$(TZ="${LOCAL_TZ:-America/Denver}" date '+%Y-%m-%d')
fi
echo "$TARGET_DATE"
```

When past-midnight handling triggers, route through the backfill verification below (check the day-tracking record exists; warn if not).

**Backfill mode — "for yesterday" or an explicit date:** if the user says "run check-in for yesterday", "log yesterday", or names a specific past date, use that date instead. Compute yesterday as:

```bash
TZ="${LOCAL_TZ:-America/Denver}" date -d 'yesterday' '+%Y-%m-%d'
```

Before proceeding, verify a day-tracking record already exists for the target date:

```bash
jq -c --arg d "YYYY-MM-DD" 'select(.date == $d)' data/day-tracking.ndjson
```

If it exists and the evening fields (`rating`, `energy`, `focus`, `mood`, `hyperfocused`) are null, proceed with Steps 1–5 using that date. If evening fields are already populated, confirm with the user before overwriting. If no record exists at all, warn the user and ask whether to append a fresh record for that date (Step 4's append branch).

---

## Step 0a — On-demand health fetch (fail-safe)

Pull the freshest health data for `$TARGET_DATE` **now**, at check-in time, so Step 3b's rating feedback and Step 4's record read tonight's actual sleep and activity — not a stale midday snapshot. Evening is the reliable moment: by now last night's sleep is fully synced (an early-morning fetch returns null sleep).

```bash
python3 automations/scripts/auto_fetch_health.py "$TARGET_DATE" 2>&1 | tail -4
```

The fetch **updates the day's row in place, keyed by date** — it never duplicates a row, and an unchanged fetch returns without committing. It also recomputes the record's `qqrt` sleep composite (via `backfill_qqrt.py`) after writing, then writes the habit rows the watch can answer (`derive_sleep_habit.py` for `sleep-on-time`, `derive_workout_habits.py` for habits with a `workout:` block), so Step 2 finds them already logged.

**Fail-safe:** on any error (health connector not configured, credentials unset, network/API failure), print `🟡 On-demand health fetch skipped (non-blocking): <reason>` and continue — the check-in reads whatever is already on the record. If no health connector is set up at all, skip this step silently.

**Backfill / past-date runs:** still fetch `$TARGET_DATE` — a past day's data is fully synced, so this just refreshes it.

---

## Step 0b — Pull Trello completions into repo (fail-safe)

Run **before** focus review and habit tracker so cards the user checked off via the phone widget land in `tasks.ndjson` and `habits-daily.ndjson` first. Otherwise Step 1 misreports focus completion and Step 2 prompts the user about habits already done on the widget.

```bash
python3 automations/scripts/trello_writeback.py sync 2>&1
```

Output is a JSON counters block (`tasks_completed`, `habits_logged`, etc.). On error: print `🟡 Trello sync failed (non-blocking): <error>` and continue — every later step reads from local NDJSON, so a missed sync only means the widget state isn't reflected; the check-in still completes.

If `TRELLO_DASHBOARD_BOARD_ID` is not set in `.env`, skip this step.

(The render half runs later in Step 4b, after the day record is written.)

---

## Step 0c — Reconcile the inbox ↔ task system (fail-safe)

Run the **bidirectional Step 0 reconciliation** from [`pfc-email-triage`](../pfc-email-triage/SKILL.md) — this is where starred emails enter the task system:

- **Reverse:** every open task linked to an email (`source_email_thread_id`) whose message left the inbox or lost its star → mark the task done with `source: "email-sync"` and append to `task_events.ndjson`.
- **Forward:** every starred inbox email with no linked task → auto-create a task, priority from the star type, area inferred from the subject, linked by `source_email_thread_id`. Dedup by thread id across live + archive.

Print one-line summaries (`📧 reconciled N task(s)` / `📧 auto-created N task(s)`). On any connector error: `🟡 email reconciliation skipped: <error>` and continue. If no email connector is configured, skip silently.

---

## Step 0d — Catch a missed check-in from a previous day

A day that isn't written down within about a day is hard to recall accurately later. The `scripts/hook-missing-checkin.sh` SessionStart hook is the primary catch; this step is the backstop for sessions that start *inside* the check-in (the hook already fired and was declined, or the session started before the gap).

**Window is yesterday and the day before, nothing older.** Past about two days the day can't be recalled well enough to rate, so an older offer can only be declined.

```bash
python3 - <<'PY'
import json, os, subprocess
from datetime import date, timedelta
tz = os.environ.get("LOCAL_TZ", "America/Denver")
today = subprocess.run(["date", "+%Y-%m-%d"], env={**os.environ, "TZ": tz},
                       capture_output=True, text=True).stdout.strip()
rated = set()
with open("data/day-tracking.ndjson") as f:
    for line in f:
        if line.strip():
            r = json.loads(line)
            if r.get("rating") is not None:
                rated.add(r["date"])
t = date.fromisoformat(today)
gaps = [str(t - timedelta(days=i)) for i in range(1, 3)
        if str(t - timedelta(days=i)) not in rated]
print(" ".join(gaps) if gaps else "none")
PY
```

If the output is `none`, say nothing and continue. Otherwise surface **only the most recent gap**, in one line, and offer to do it right after tonight's: *"You didn't check in Friday either — want to do that one after this?"* One offer, no stacking, no comment on the gap itself.

On a yes, finish tonight's check-in first, then re-run this skill for that date via the Step 0 backfill branch. On a no, drop it; the hook raises it again next session.

**Never fabricate `energy` / `mood` / `focus` for a day the user can't recall.** Leave them null and write what the records actually show (health data, completed tasks, calendar, git log) to `evening_notes`, labeled as reconstructed. A guessed rating silently skews every trend the system computes.

---

## Step 1 — Focus review

```bash
FOCUS=$(jq -c 'select(.date == "YYYY-MM-DD")' 6-tasks/_data/daily-focus.ndjson)
```

**If `$FOCUS` is empty, or its `chosen` list is empty:** output one line — `Nothing was chosen from the menu today.` — and skip to Step 1b. That is a normal day, not a miss: do not list the menu rows that were not chosen. (A record from before the menu holds `critical` and `bonus` ids; read those as the chosen ones.)

**Otherwise,** look up each task in `chosen`:

```bash
jq -c 'select(.id == "TASK-ID")' 6-tasks/_data/tasks.ndjson 6-tasks/_data/tasks-archive.ndjson
```

Show as a checklist — done or still open. An unfinished one needs no action: it carries to tomorrow's "On it" line by itself for one day.

**Ask once if anything was actually done that isn't reflected.** Widget completions land in Step 0b; if a chosen task still shows open and the user might have finished it without checking the card, ask one line: "Any of these actually done that aren't checked off?" For each yes, route through `pfc-complete-task` so the task, its event and any linked email all update consistently. Ask it even when everything already shows done (extra work may have happened). Skip the question only when nothing was chosen today.

---

## Step 1b — Active project status

Surface velocity for every active project so drift is visible at end-of-day.

```bash
jq -c 'select(.active == true)' 5-projects/_data/projects.ndjson
```

For each active project, render one line:

```
<name>  [====------] 40%  velocity X.X parts/wk → est <YYYY-MM-DD>  vs deadline <YYYY-MM-DD>  🟢|🟡|🔴
```

Velocity calc:
- `days_elapsed = today - started`
- `parts_per_day = completed_parts / max(1, days_elapsed)`
- `est_completion = today + ceil((total_parts - completed_parts) / parts_per_day)` if `parts_per_day > 0`
- 🟢 if `est_completion ≤ deadline` · 🟡 if ≤7 days late · 🔴 if >7 days late

If a project went 🔴 today, ask one question: "Want to reset the deadline, drop scope, or just note it?" — log the answer to the project file's notes field if any. Don't push a full re-plan at end of day.

---

## Step 2 — Habit tracker

```bash
# List ONLY active daily habits (the daily_habits: block) — id + description.
# Do NOT `cat` the whole schema: it also prints monthly_habits: and deprecated_habits:,
# and surfacing a retired habit here is an easy bug to introduce (see guard below).
awk '
  /^daily_habits:/      {b="d"; next}
  /^monthly_habits:/    {b="m"; next}
  /^deprecated_habits:/ {b="x"; next}
  /^[a-zA-Z_]/          {b=""}
  b=="d" && /^  - id:/          {sub(/^.*id:[ ]*/,""); gsub(/"/,""); id=$0}
  b=="d" && /^    description:/ {sub(/^.*description:[ ]*/,""); gsub(/"/,""); print id" — "$0}
' config/habit_schema.yaml
jq -c 'select(.date == "YYYY-MM-DD")' 7-habits/_data/habits-daily.ndjson
```

Show each **due-today** daily habit you log by hand and whether it's been logged today. Leave out the ones a feed logs (`auto_derived: true`) and the hand-rated ones (`scored: false`): neither is ever asked about here (`7-habits/AGENTS.md` § Two kinds of habit). For any unlogged habits, ask if completed and offer to log inline.

**Show only habits due today.** A dozen daily habits in one nightly table turns the check-in into a chore, and degraded logging corrupts every derived focus light downstream. Build the shown set as:

- `frequency >= 5`/week → show every night.
- `frequency < 5`/week → show only if the week's reps are not yet met, counting from Monday. On the last night of the week with reps still owed, show it regardless.
- Monthly habits → see the Sunday sweep below.

**Monthly habits get a Sunday sweep, not a once-a-month scramble.** On **every Sunday**, and on **each of the last 5 days of the month**, show every monthly habit whose month reps are not yet met. Otherwise don't show them. Surfacing them only at month-end lets weeks of real reps go unlogged, and an unlogged rep reads the same as a missed one at compute time.

```bash
TZ="${LOCAL_TZ:-America/Denver}" date -d "$TARGET_DATE" '+%u'   # 7 = Sunday
TZ="${LOCAL_TZ:-America/Denver}" date -d "$TARGET_DATE +5 days" '+%d'  # <= 05 means last 5 days of month
awk '/^monthly_habits:/,/^deprecated_habits:/' config/habit_schema.yaml | grep -E '^  - id:|^    frequency:'
jq -r --arg m "$(echo "$TARGET_DATE" | cut -c1-7)" \
  'select((.date // "") | startswith($m)) | select(.completed) | .habit_id' \
  7-habits/_data/habits-monthly.ndjson | sort | uniq -c
```

Render them in the same table as the daily habits, tagged `(monthly)`, with the month's rep count so the question is answerable (`social-time (monthly) — 0 of 1 this month`). Log each rep with the monthly block in `pfc-log-habit` (one row per rep date), dated the day it actually happened when the user names one, otherwise `$TARGET_DATE`. **Never write `completed: false` for a monthly habit:** a monthly rep is counted, not streaked, so a "no" is simply no row.

**Use the calendar to PRE-FILL candidate dates, never to log a rep.** If a monthly habit tends to land on the calendar, `list_events` the month and offer the matching dates as a checklist ("Game night shows on 1/4 and 1/18 — which ones did you make?"). That turns an unanswerable "how many times this month?" into a yes/no per row. **The calendar is a candidate list, not evidence:** an event does not mean it happened (a recurring event is the weakest evidence, since it repeats whether or not anyone shows up), and people do things they never put on the calendar. Auto-log nothing from the calendar; every candidate needs the user's yes. An event the user explicitly marked as missed in its title counts as a no without asking.

A habit not shown is simply absent from the log — absence is interpreted as a miss at compute time, never written as one (`7-habits/AGENTS.md`). Do NOT write `completed: false` for a habit that was never shown. The "anything unmentioned in an active check-in logs as `completed: false`" convention applies only to habits that were actually shown.

**Guard — surface ONLY active daily habits, NEVER retired ones.** Ask about and log *only* the ids the awk above emits (the `daily_habits:` block). Anything under `deprecated_habits:` is retired — never ask about it, never log it. If a retired id gets logged by mistake, delete that entry from `habits-daily.ndjson`.

**Render the habit list as a TABLE, never a comma-separated inline list** — one row per habit, columns `Habit | State` (done / missed / skipped / **?** = unlogged, asking). A run-on list is hard to scan and habits get dropped in it. This holds any time a habit set is shown for confirmation.

**Three possible states per habit:** done, missed, or **skipped** (structurally unavailable — e.g. a shared-reading habit on a night the other person isn't there). If the user says "skipped", or the reason is obvious from context, log it with `skipped:true, completed:false, skip_reason:"..."` via the skip branch in `pfc-log-habit`. Skipped days drop out of completion math; missed days count against it. Default to **missed** when unclear — don't over-mark as skipped.

**Infer a structural skip from the calendar rather than asking, when you can.** If a habit depends on other people being present and an all-day calendar event says they're away (travel, a trip, someone else's week), auto-log `skipped:true` with the calendar event as `skip_reason` instead of asking. Note that all-day events use an exclusive `end.date`. If the calendar lookup fails, fall back to asking.

**Never miss twice.** After logging, check each shown habit for two consecutive misses:

```bash
TODAY=$(TZ="${LOCAL_TZ:-America/Denver}" date '+%Y-%m-%d')
YDAY=$(TZ="${LOCAL_TZ:-America/Denver}" date -d yesterday '+%Y-%m-%d')
jq -r --arg t "$TODAY" --arg y "$YDAY" \
  'select(.date==$t or .date==$y) | select(.completed==false and (.skipped//false)==false) | .habit_id' \
  7-habits/_data/habits-daily.ndjson | sort | uniq -c | awk '$1==2 {print $2}'
```

For each habit that comes back, print **one line** offering its `ramp.two_minute` from `config/habit_schema.yaml` — e.g. "Two in a row on guitar. Two-minute version: sit down and play one song." One miss is noise; say nothing. Two is the trigger. No lecture, no streak talk, and do not repeat it later in the same check-in. See [`docs/habit-mechanics.md`](../../../docs/habit-mechanics.md) § Never miss twice.

**Habits with an objective signal — pre-fill, don't ask blind.** If today's day-tracking `health` block already answers a habit (e.g. a tracked workout in `health.workouts` for an exercise habit), present it pre-filled for a one-tap confirm instead of asking cold. The habit log stays the source of truth — the health data is a prompt, not an auto-write.

**Bedtime-adjacent habits are asked RETROSPECTIVELY, for last night.** Habits that happen after the check-in (phone out of the bedroom, in bed by a target time, an evening wind-down) can't be known for tonight, and there's no morning ritual to catch them. Ask about them for **last night** and log them dated `$TARGET_DATE − 1 day`:

```bash
YESTERDAY=$(TZ="${LOCAL_TZ:-America/Denver}" date -d "$TARGET_DATE -1 day" '+%Y-%m-%d')
```

**Exception: a habit that logs itself is never asked.** `sleep-on-time` is written by `derive_sleep_habit.py` from the watch's sleep data during Step 0a, so by Step 2 its row for the night is already there. Show it in the table like any other row (`done` / `missed`, or absent when the watch recorded no sleep that night) and do not ask about it or log it by hand. The same goes for any other habit a deriver writes. Habits with a `workout:` block are pre-filled from the watch but stay askable, because a workout done without starting the watch still counts.

Phrase the questions in the past tense ("Phone out of the bedroom last night?"). Guard against double-logging: skip either habit for the yesterday date if it's already present in `habits-daily.ndjson`. Do NOT log these for tonight's date — tonight's get asked at tomorrow's check-in.

---

## Step 3 — Ask evening questions

1. **Energy** (1–5)
2. **Focus** (1–5)
3. **Mood** (1–5) — the general sense of well-being **across the day as a whole**, not the peak moment. Take the number at face value; don't discount it for what happened in the day.
4. **Hyperfocused / inflexible today?** (yes/no — `hyperfocused` field)
5. **Evening notes** — one line reflection (optional)

**`rating` is DERIVED, never asked:** compute `round(mean(energy, mood, focus))` and store it (same rule as `pfc-log-day` — components beat an integrative guess, and many readers depend on the stored field).

Do NOT ask about sickness. Do NOT ask about sleep (auto-fetched in Step 0a). Do NOT ask an overall day rating.

**Never ask for a value that a habit already answers.** If the day record carries a field that mirrors a tracked habit (an exercise flag, a reading flag), derive it from the Step 2 habit log for the same date instead of adding a question.

**Do NOT tag or discount days for external events.** There is no `life_event` field. Events (a great evening, a concert, a milestone) are a normal, frequent part of a life, not noise to filter out — and since mood is rated for the day as a whole, a good number on an event day is a real reading. Never write a "the high mood was just the event" line into the record, the notes, or the chat. Describe what happened in `evening_notes`; that's it.

---

## Step 3b — Day rating feedback

After ratings are captured, offer a brief interpretation tied to today's observables, OR probe with one question when no signal is obvious. The point is to help the user notice the driver — not lecture, not narrate.

**Observables to scan (already in hand from earlier steps):**
- Chosen tasks done (Step 1: done / chosen)
- Manual habit completion (Step 2: done / tracked-manual)
- `hyperfocused` (Step 3 answers)
- Project velocity flags (Step 1b: any 🟡 or 🔴)
- Sleep + activity if auto-fetched onto the day's record (`health.sleep_hours`, `health.active_zone_minutes`)
- **Sleep timing** when available (`health.sleep_bedtime`, `health.sleep_wake_time` — ISO 8601 with timezone offset) — late bedtime and early wake often predict a low next-day rating independently of total hours. If the fields are absent, skip silently. Display in 12-hour AM/PM per the chat-time rule.

**Strong-signal patterns — name the driver in one sentence, then move on:**
- Rating 4–5, focus mostly done, habits mostly hit → "Focus and habits both landed — that tracks."
- Rating 1–2, focus mostly skipped → "Focus didn't land (X of Y done) — likely the rating driver."
- Rating 1–2 + `hyperfocused: true` → "Hyperfocus today."
- Rating 1–2 + short sleep (when health is populated) → "Short sleep last night usually shows up as low energy + mood."
- **Mismatch** (rating ≥ 4 but most focus skipped, or rating ≤ 2 but most done) → flag it and probe: "Rated 4 but 1 of 3 focus done — what made the day feel good?"

**No strong signal — probe with ONE question:**
- Rating ≤ 2: "Day rated low — anything specific that pulled it down?"
- Rating ≥ 4: "Day rated high — what worked?"
- Rating = 3: skip the probe. Neutral days don't need narrative.

If the user answers, append the answer to `evening_notes` (concatenated with the Step 3 reflection, separated by `; `) before Step 4 writes. Keep `evening_notes` under ~200 chars — trim if needed.

**Hard rules:** one sentence of interpretation max · one probe question max · skip entirely if ratings were skipped · don't probe on rating = 3 · don't repeat back the ratings just given.

---

## Step 3c — The one review

Reviews run one at a time on every surface; the evening check-in shows the same one.

```bash
python3 automations/scripts/review_forms.py
```

- **`null`** → print exactly `No reviews due tonight.` and go to Step 4. Do not make one up.
- **A review** → show its form and apply the answers with `/pfc-review` (Mode A, steps 2 to 4): at most 3 rows, answered in one reply. It applies, stamps and commits on its own.
- "Not tonight", or no answer → move on. Do not stamp it; it is up again next time.

Never show a second review, how many are due, or how late one is.

---

## Step 4 — Update record

First check whether a record already exists for the target date:

```bash
RECORD_EXISTS=$(jq -c --arg d "YYYY-MM-DD" 'select(.date == $d)' data/day-tracking.ndjson | head -1)
```

There is no `life_event` field — days are never tagged or discounted for external events (see Step 3).

**Branch A — a record already exists for the day (e.g. the health fetch created it):** update in place.

```bash
tmp=$(mktemp)
jq -c \
  --arg date "YYYY-MM-DD" \
  --argjson sick false \
  --argjson rating N \
  --argjson energy N \
  --argjson focus N \
  --argjson mood N \
  --argjson hyperfocused false \
  --arg notes "..." \
  'if .date == $date then . + {sick: $sick, rating: $rating, energy: $energy, focus: $focus, mood: $mood, hyperfocused: $hyperfocused, evening_notes: $notes} else . end' \
  data/day-tracking.ndjson > "$tmp" && mv "$tmp" data/day-tracking.ndjson
```

**Branch B — no record exists yet for the day:** append a fresh record with `null` for health fields (auto-fetch will backfill later).

```bash
jq -cn \
  --arg date "YYYY-MM-DD" \
  --argjson rating N \
  --argjson energy N \
  --argjson focus N \
  --argjson mood N \
  --argjson hyperfocused false \
  --arg notes "..." \
  '{
    date: $date,
    rating: $rating,
    energy: $energy,
    focus: $focus,
    mood: $mood,
    sick: false,
    hyperfocused: $hyperfocused,
    notes: null,
    evening_notes: $notes,
    health: {
      sleep_minutes: null,
      sleep_hours: null,
      awake_minutes: null,
      sleep_deep_minutes: null,
      sleep_rem_minutes: null,
      sleep_light_minutes: null,
      resting_hr_bpm: null,
      active_zone_minutes: null
    }
  }' >> data/day-tracking.ndjson
```

**Critical:** do NOT run Branch A's update-in-place jq against a missing record — the predicate silently never matches and every field drops on the floor with exit 0.

---

## Step 4b — Refresh Trello dashboard (fail-safe)

The completion-pull half of the Trello sync already ran in **Step 0b**. This step re-renders so the board reflects today's writes. No card is moved by hand: `🍽️ Pick from these` is rendered from the day's menu, and from 6 PM it also shows tomorrow's.

**This step is fail-safe:** any error here is logged but does not block the commit step. If Trello is down, the check-in still records normally.

1. **Fetch Calendar, then render.** A live session is the only place that can reach the calendar connector, so the check-in refreshes the one calendar-fed list (`🗓️ Week`) and its cache, `data/calendar-cache.json`, which every bare render, the web Week band and the TRMNL week screen read (the optional daily sync job also refreshes the cache each morning). This mirrors `pfc-render-trello` Step 1; follow it for the exact JSON shape and the cache write.

   a. **Calendar** — `mcp__claude_ai_Google_Calendar__list_events` on the in-scope calendars for the next 7 days from `$TARGET_DATE`, excluding the out-of-scope calendars listed in `docs/calendar-scheduling.md`. **Preserve `recurringEventId`** (the renderer uses it to drop recurring noise). Save to `/tmp/pfc-calendar-events.json`. If the calendar connector is unavailable, skip the fetch — the render then skips that list with a 🟡.

   b. **Render**, passing the calendar flag if the fetch succeeded:
   ```bash
   python3 automations/scripts/trello_render.py \
     --calendar-events /tmp/pfc-calendar-events.json 2>&1
   rm -f /tmp/pfc-calendar-events.json
   ```

   On any error (calendar fetch OR render): print `🟡 Trello render failed (non-blocking): <error>` and continue. A missed calendar fetch just leaves that list stale until the next render.

2. If `TRELLO_DASHBOARD_BOARD_ID` is NOT set, skip this step entirely.

---

## Step 4d — Plan tomorrow

Two jobs — trickle the quarter's Current Focus into view, then show tomorrow's task menu — so the choice can be made tonight if the user wants to. Choosing is optional: the menu is there in the morning either way.

```bash
TOMORROW=$(TZ="${LOCAL_TZ:-America/Denver}" date -d tomorrow '+%Y-%m-%d')
```

Use `$TOMORROW` everywhere below — never `$TARGET_DATE` (tonight's date, already closed out above) and never the raw `currentDate`.

**Wide-open-day check (runs first).** Before the menu, test whether tomorrow is a wide-open day — the shape that reliably produces one accomplished thing out of ten. Two conditions, both required:

1. `TZ="${LOCAL_TZ:-America/Denver}" date -d "$TOMORROW" '+%A'` is Saturday or Sunday, or tomorrow is a holiday / known PTO day.
2. `list_events` for `$TOMORROW` (all in-scope calendars) shows **under ~2 hours** of hard commitments — timed, opaque, non-all-day events.

If both hold, offer it as a single line and let the user decide:

> 🟡 Tomorrow looks wide open — 1h of commitments on a Saturday. Want me to build an open-day plan now? (`/pfc-plan-open-day $TOMORROW`)

**If they say yes: invoke `pfc-plan-open-day` for `$TOMORROW` and skip the rest of Step 4d entirely** — on that day the whole day is the plan.

If they say no, or either condition fails, continue with the normal flow below.

Why this lives here and not in a morning ritual: a morning intention to run the planning skill goes invisible overnight. A plan built the evening before already exists at wake-up.

### Current Focus trickle (read-only)

Display what the user has chosen to be on this quarter *before* tomorrow's menu, so any choice is made with the quarter's focuses in view. Keeping a focus in perception is what keeps a long-running interest alive between the days you actually touch it.

```bash
python3 automations/scripts/focus_status.py --write
```

Show as one compact table — `Code | ● | Focus | Rate | Landing` — grouped by tier (🧱 Foundations first, then 🎯 Active Pursuits), sorted by `code` within each group. `●` is 🟢/🟡/🔴; leave parked and resting ones out. `Rate` is the primary vehicle's `<completed> of <target>`.

Print each focus's linked vision slug beside it when `link.type == "vision"` — identity is what keeps a long-running interest alive, and the vision line is the identity statement ("become a musician," not "practice guitar").

One line if nothing's off; note in a single line if a pursuit is 🔴 or has no landing. Don't turn this into a to-do — it's a reminder of trajectory. If any focus has `weeks_red >= 2`, note it in **one line** and point at `/pfc-focus` — do NOT run the four-way choice here. That belongs to `/pfc-focus`; running it nightly makes it wallpaper. Full management is `/pfc-focus`.

**Back on track — one focus per night.** After the trickle table, when any focus is 🔴 or 🟡, pick exactly **one** and propose a single lowest-friction re-entry step for tomorrow. Selection: 🔴 before 🟡; rotate deterministically within that ordering (sort off-track focuses by status then title; index = day-of-month mod count) so consecutive nights spread across the set instead of hammering one item. The step comes from the focus's **landing anchor** — it is the external start trigger, not a discipline ask: "Guitar is 🔴 — want 10 minutes at the guitar tomorrow lunch, music on before you sit down?" If the user takes it and it's task-shaped, add it with `pfc-add-task` and choose it for tomorrow (below). One item, one line, one offer, drop it silently on a no — never walk the full red list here; that's `/pfc-focus` and the weekly review. Skip entirely when nothing is off. The TRMNL `pfc-back-on-track` screen shows the whole off-track set ambiently; this step's job is converting one row of it into motion.

### Tomorrow's menu

The menu is built by rule, the same for every surface (`automations/scripts/task_menu.py`): up to five ranked tasks, up to three from the back burner, each resting after three days in view. Never rank by hand and never add rows.

```bash
python3 automations/scripts/web_data.py --home | jq '.tomorrow_menu'
```

It is filled from about 6 PM; before that it is `null`, so say `Tomorrow's menu shows after 6 PM.` and go to Step 5.

Print one numbered table (`# | Task | Why here`), titles only, never ids, in three groups: **On it tomorrow** (`on_it`, already chosen or carried from today), **Pick from these** (`ranked`), **From the back burner** (`back`, with its `label`). Then ask once: *"Want to choose any for tomorrow? A number is enough, or leave it."*

For each number, take that row's `id`:

```bash
python3 automations/scripts/web_write.py choose "$TOMORROW" TASK-ID            # "I'll do this"
python3 automations/scripts/web_write.py skip-suggestion "$TOMORROW" TASK-ID   # "Not today"
```

Each saves, commits and pushes by itself, and refuses while its data file has uncommitted edits, so **run Step 5 first, then these**. No answer means nothing is chosen, and that is fine: never choose for the user, and never count what was left.

**Size against the day.** If tomorrow's free windows (`0-me/schedule-patterns.md`, `docs/calendar-scheduling.md` § Focus-task scheduling) are mostly blocked and the user chooses an L or XL task, say so in one line and offer to break it down.

The menu does not go on the calendar. When the user wants a time for a chosen task, `/pfc-schedule-focus` places it on the day.

---

## Step 5 — Commit

```bash
git add data/day-tracking.ndjson 7-habits/_data/habits-daily.ndjson 7-habits/_data/habits-monthly.ndjson \
  6-tasks/_data/daily-focus.ndjson 6-tasks/_data/tasks.ndjson 6-tasks/_data/task_events.ndjson data/review-ledger.ndjson
git commit -m "checkin: record YYYY-MM-DD"
git push
```
