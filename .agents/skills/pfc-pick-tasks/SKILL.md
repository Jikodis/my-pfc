---
name: pfc-pick-tasks
description: Show today's "Pick from these" menu of tasks and record what the user chooses. Use when the user says "pick tasks", "what should I work on", "suggest tasks", "next task", "what's important", or "prioritize".
---

# Pick Tasks

Show the day's menu and record what the user chooses. The user chooses; nothing is picked for them.

## Step 0: Pull Trello completions into the repo first (fail-safe)

Run this **before** reading the menu. Cards the user checked off from the phone widget have not reached `tasks.ndjson` yet, so skipping it offers tasks that are already done.

```bash
python3 automations/scripts/trello_writeback.py sync 2>&1
```

The output is a JSON counters block (`tasks_completed`, `habits_logged`, and so on). On error: print `🟡 Trello sync failed (non-blocking): <error>` and continue. Every later step reads local NDJSON, so a missed sync only means widget state isn't reflected yet.

If `TRELLO_DASHBOARD_BOARD_ID` is not set in `.env`, skip this step.

**Never ask the user which tasks they completed before running this.** The board already holds the answer.

## Step 1: Hand-off batch (before the menu)

Count the open tasks that do not need the user at all:

```bash
jq -r 'select(.status == "open" and (.deferred != true) and .agent_doable == "yes") | .description' 6-tasks/_data/tasks.ndjson
```

If there are 3 or more, lead with one line (*"N of these don't need you. Want to hand them to an agent instead?"*) and list up to 5 by title. Offer it **once**, then move on. A task an agent can finish is never on the menu: the menu is for work only the user can do. The field is defined in `config/task_schema.yaml`.

## Step 2: Print the menu

```bash
python3 automations/scripts/web_data.py --home | jq '.menu'
```

This is the same menu the home page, Trello, the wall screen and the reMarkable show. Never rank by hand and never build it from `tasks.ndjson`: the rules live in `automations/scripts/task_rank.py` (overdue and nearly due tasks take turns with the priority order, AA first) and `automations/scripts/task_menu.py` (what rests, what carries over). They already leave out deferred and blocked tasks, and they never filter by day of week: a top-priority task shows on a rest day too, and the user decides.

Print one table, numbered straight through so the user can answer "2", in three groups. Leave out an empty group:

1. **On it today** (`on_it`): already chosen. Add `(from yesterday)` when `from_yesterday` is true.
2. **Pick from these** (`ranked`): each with its `why`.
3. **From the back burner** (`back`): each with its `label`.

| # | Task | Why here |
|---|------|----------|

After the table, print one line per row of `.project_steps`, if any: `Next in <project>: <title>`. Project tasks are never menu rows, so this is where they reach the day.

Name tasks by title, never by id. Show no count of what is unchosen. With all three empty, say `Nothing on the menu today.` After 6 PM, print `.tomorrow_menu` the same way under the heading `Tomorrow`.

**If the user names a location** ("phone tasks", "at home"), print only the rows whose task has that `location`, and say how the list was narrowed.

**If the calendar already holds a row** (an event today or later whose title carries its `[task-id]`), say so in that row's why: it has a time, so it does not need choosing.

## Step 3: Record the choice

When the user names a number, take that row's `id` from the JSON:

```bash
python3 automations/scripts/web_write.py choose <date> <task_id>            # "I'll do this"
python3 automations/scripts/web_write.py unchoose <date> <task_id>          # put it back on the menu
python3 automations/scripts/web_write.py skip-suggestion <date> <task_id>   # "Not today"
```

`<date>` is the menu's own `date`. Each command commits and pushes. Any open task can be chosen, on the menu or not. Nothing is chosen unless the user says so. For an L or XL choice, offer to break it into 15-minute steps; `/pfc-schedule-focus` puts a chosen task on the calendar when they want a time.

## ADHD Momentum Notes

Include one of these contextual nudges at the bottom (pick the most relevant):
- If a row is `quick`: "Starting with a small one builds momentum."
- If no row is `quick`: "None of these is a quick one. Consider breaking one down into 15-minute chunks."
- If the menu is empty or very short: "Task list is light. Good time to capture anything floating in your head."

## Engagement overlays (apply when relevant)

These four overlays exist because *what* to work on and *whether the pick will actually launch* are different questions. Keep them to one line each — a picker that lectures stops getting used. If any of them don't describe your brain, delete them; if your profile (`0-me/profile.md` § Brain, § How to work with this brain) names other launch failures, add your own.

- **Music-on default for low-interest picks.** Whenever the chosen task is something you have no natural pull toward — chores, admin, paperwork, anything outside whatever you're currently absorbed in — append one line under the menu: **"Music on before you start — the cheapest reliable lever for low-reward chunks."** Before, not after stalling. Do not lecture; one line. Worth tracking as a hypothesis in `data/hypotheses.ndjson` so you find out whether it holds for you.

- **Flag the open-ended-creation tax.** Flag a task 🟡 when it requires generating from nothing AND holding a sequence in your head at the same time — composing music from scratch, cooking from an unfamiliar recipe, drafting from a blank document with no template. Those two demands land on the weakest faculties in this profile simultaneously. Format: `🟡 Open-ended + sequence — externalize one fixed method before starting, or expect a stall.` Don't auto-deprioritize it; just surface the cost so the choice is made with eyes open.

- **Flag tasks that won't finish in one sitting.** When a task is L/XL and can't be broken into a single-session chunk, flag it 🟡: `Won't finish in one session — being interrupted near the end is expensive, because a task forced out of focus tends to go invisible rather than resume. Prefer to break it down before starting.`

- **Surface the trigger plan on stalled re-entries.** If a chosen task's `notes` already contains a `trigger:` plan (anchor-to-running-state, person-at-start, scheduled live event, action-alarm), print it inline so it actually gets used: `Trigger plan on file: <text from notes>.` If a stalled task has no trigger plan and has carried forward repeatedly, prompt once: `This has carried 3+ times — want a trigger plan? (anchor-to-running-state is the default; person-at-start only if someone's genuinely available.)` See `/pfc-revive` for the full palette.
