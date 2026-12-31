# Agents — actions folder

Folder-scoped operational rules for any agent reading or writing in `6-tasks/`. Cross-cutting rules live in the repo-root `AGENTS.md` and take precedence when they overlap.

## File summary

| Path | Shape | Mutability |
|---|---|---|
| `_data/tasks.ndjson` | One task per line | Mutable in place (status, completed date, etc.) |
| `_data/tasks-archive.ndjson` | One archived task per line | Append-only at archive time |
| `_data/task_events.ndjson` | One event per line | **Append-only — never rewrite** |
| `_data/recurring.ndjson` | One recurring-task rule per line | Mutable via `jq`; stop a rule with `active: false` |
| `_data/daily-focus.ndjson` | One day per line | Append for new day, mutate in place during the day |

## Schema

- Task records: `config/task_schema.yaml`
- ID format: `task-YYYYMMDD-NNN` where `YYYYMMDD` is the creation date in `$LOCAL_TZ` and `NNN` is a per-day sequence number starting at `001`.
- Daily-focus records: see [`../docs/data-model.md`](../docs/data-model.md) § daily-focus.

## Recurring tasks

A rule in `_data/recurring.ndjson` ("pay the rent on the 1st") makes an ordinary task `lead_days` (default 2) before each due date, with that date as its deadline. `automations/scripts/recurring_tasks.py` runs each morning in the daily sync, or by hand. Each due date gets one task; a missed one stays open and the next still arrives. Add a rule with `pfc-add-task` § Recurring tasks. For something you want to do often rather than finish by a date, use a habit.

## Hard rules

1. **Never read the entire `tasks.ndjson` into context.** Always query with `jq`. Active files can be hundreds of records.
2. **All structured writes go through `jq`.** Never use raw `echo >>`, `sed`, or string concatenation on NDJSON — escaping and type handling will eventually bite you.
3. **Task events are append-only.** Even when correcting a mistake, append a corrective event (e.g. `reverted`); do not edit prior events in place.
4. **Mutating updates require the atomic temp-file pattern** to avoid clobbering the file on a partial write:
   ```bash
   jq -c 'if .id == "TASK-ID" then . + {status:"done", completed:"YYYY-MM-DD"} else . end' \
     6-tasks/_data/tasks.ndjson > data/.jq_update.tmp \
     && mv data/.jq_update.tmp 6-tasks/_data/tasks.ndjson
   ```
5. **Always log lifecycle events to `task_events.ndjson`** when changing task status — creation, completion, deferral, archive. The rolling reviews and trend analysis depend on it.
6. **Date stamps are derived in `$LOCAL_TZ`.** Never trust the system-injected `currentDate`. See repo-root `AGENTS.md` § Dates and time.

## Canonical query patterns

```bash
# All open tasks, high urgency
jq -c 'select(.status == "open" and .urgency == "high")' 6-tasks/_data/tasks.ndjson

# One task by id
jq -c 'select(.id == "task-20260412-001")' 6-tasks/_data/tasks.ndjson

# Today's daily-focus record
TODAY=$(TZ="${LOCAL_TZ:-America/Denver}" date '+%Y-%m-%d')
jq -c --arg d "$TODAY" 'select(.date == $d)' 6-tasks/_data/daily-focus.ndjson
```

## Archival policy

Audits and health checks **never** archive tasks. Archival happens in exactly two places: during the `stale-task-triage` rolling review, and when the live `tasks.ndjson` grows past roughly 200 lines. If you notice the live file is getting long during any other run, report it informationally — do not move records into the archive.

Archiving means moving `status: "done"` records out of `_data/tasks.ndjson` and appending them to `_data/tasks-archive.ndjson`. Completed tasks are never deleted: `pfc-add-task`'s duplicate check and `pfc-email-triage`'s thread dedup both query the archive, so dropping records there would let handled items respawn.

## The daily task menu

Each day offers a short menu to choose from, not an assignment. The user chooses; nothing is picked for them.

- **Up to 5 ranked rows**: overdue and nearly due tasks take turns with the priority order, AA first, with at least one quick task (XS or S) when there is one
- **Up to 3 back-burner rows**: the tasks not seen for longest, so nothing in the backlog is forgotten

The rules are Python, never judgement in chat: `automations/scripts/task_rank.py` (the order) and `automations/scripts/task_menu.py` (what rests, what carries over). Agent-doable, deferred and blocked tasks are never offered.

- **It rotates.** A row shown three days running rests for four, because a list that never changes stops being read. A task due soon does not rest.
- **"I'll do this"** (`web_write.py choose`) moves a task to "On it today". Any open task can be chosen, on the menu or not. Not done by night, it stays in view one more day.
- **"Not today"** (`web_write.py skip-suggestion`) hides a task for that day. It stays open.
- **"Put back"** (`web_write.py unchoose`) undoes a choice.
- **Choosing nothing is a normal day.** Never count, list or comment on menu rows that were not chosen.

Every surface reads the same menu: `python3 automations/scripts/web_data.py --home | jq '.menu'`, and `.tomorrow_menu` from about 6 PM.

One record per date in `_data/daily-focus.ndjson`: `{date, menu, back, chosen, skipped}` (field list: `docs/data-model.md`). It is saved by the daily sync or by the first choice of the day (`web_write.py store-menu`), and never for a date beyond tomorrow, because a plan made further ahead is wrong by the time it arrives. Records from before the menu hold `critical` and `bonus` instead; they are still valid history. Completing a task does not touch this file: the completion event in `task_events.ndjson` is the record.

**Project tasks** are never menu rows. A task in an open project is listed under it on the web Projects page (`home_data.project_home`), and the next one of each active project, the lowest open `sequence` first, is on the Next project steps card (`.project_steps`). A task left over from a finished project goes back to the task list. **Work tasks** (`work: true`) are only on the web Work tab and the reMarkable's `5 - Work` page, until they are copied into the job's system and moved out.

## Task breakdown

Any time a task feels too big, offer to break it down into 15-minute chunks. ADHD context: overwhelm often prevents starting — the problem is usually the task definition, not motivation. See `pfc-pick-tasks` skill for stale task triage during reviews.

**The first sub-step must be doable in two minutes.** When a task gets broken down, size the *first* step so starting it costs almost nothing — "open the file", "put the case by the door", "open the course" — not "draft the section" or "review the doc". If the first step would take longer than two minutes, break it down again.

Why the first step specifically: the effort-cost calculation prices the *first* action, not the average one. A 15-minute task whose first step is 15 minutes reads as "not worth it"; the same task whose first step is 30 seconds fires. See [`docs/habit-mechanics.md`](../docs/habit-mechanics.md) § The two-minute first step.

## Agent delegation — the `agent_doable` field

Starting is often the hardest part of a task, not the ability to do it. So the cheapest route through a stalled task is often **not being the one who does it**. Every open task carries `agent_doable` (definition in `config/task_schema.yaml`):

| Value | Meaning | Example tasks |
|---|---|---|
| `yes` | A browser agent drives it start to finish; the user approves the result | Research a product and summarize the reviews, fill out an online form, reorder a household item |
| `partly` | Agent does the setup or research; the user does the one irreducibly human step (a call, a signature, being somewhere, talking to a person) | Plan a trip (agent drafts options, user picks and pays), sort a cluttered inbox folder |
| `no` | Only the user: their learning, their body, their relationships, their creative voice | Practice an instrument, work through a course, write a letter to a friend |

Rules:

1. **Set it at capture time.** `pfc-add-task` asks or infers. Unclassified (`null`) is only for older records.
2. **A `no` must be defensible.** "Only I can do it" means the *doing* is the point (learning, presence, voice) or it needs the user's body in a place. "It'd be faster if I did it" is not a `no`.
3. **Never mark a relationship or parenting conversation `yes`.** An agent may prepare the material; the conversation is the user's.
4. **`yes` tasks batch.** They are meant to be run several at once in separate browser tabs and supervised, not put one at a time on the menu. Pull the batch with:
   ```bash
   jq -r 'select(.status == "open" and .agent_doable == "yes") | .id + " — " + .description' \
     6-tasks/_data/tasks.ndjson
   ```

## Slippage / pfc-revive

See `../5-projects/AGENTS.md` § Slippage — the skill spans tasks + projects, and projects are higher-stakes (vision/values aligned). Task-side triggers are: open task ≥30 days, high-impact open task ≥7 days, same task chosen ≥3 days without completion.

## See also

- [Canonical query patterns](#canonical-query-patterns) above — the canonical reference for query/update patterns.
- [`docs/data-model.md`](../docs/data-model.md) — full schemas for tasks, events, daily-focus.
