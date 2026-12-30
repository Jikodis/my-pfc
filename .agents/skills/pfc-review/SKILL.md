---
name: pfc-review
description: Do the one due rolling review as a short form in chat, apply a form filled on another surface, or run the reviews the agent does alone. Use when the user says "review", "do a review", "next review", "catch up on reviews", "run my reviews", "/pfc-review", "what reviews are due", or when a surface sends "/pfc-review <id> answers <json>".
---

# Reviews: at most 3 rows, one at a time

Reviews are a **rolling ledger** (`data/review-ledger.ndjson`, schema `config/review_ledger_schema.yaml`), each row with a cadence and a `mode`. `automations/scripts/review_forms.py` picks **the one review up now** and builds its form of at most 3 rows; every surface shows that same form:

| Surface | How the user does it |
|---|---|
| Web home page ("What needs you" card) and `/review` | Taps a choice per row, presses Save; the chat drawer runs `/pfc-review <id> answers <json>` |
| reMarkable `4 - Review` page (optional) | Circles and writes; `remarkable_sync.py` runs `/pfc-review <id> answers <json> unattended` |
| Evening check-in, or this skill in chat | Mode A |
| Trello, TRMNL | Read only |

**Which review** (`current_review`; the script's docstring has the rules):

1. **The four big reviews**, each while its window is open, one part at a time, by name ("Quarterly review, part 1 of 3: Focus re-pick"): weekly on Sunday and Monday; monthly the 4th to 8th; quarterly the 9th to 15th of January, April, July and October; yearly January 16 to February 5. A part left unanswered waits for the next window.
2. A review an agent run **flagged**.
3. The other due reviews: never done first, then the tiers take turns.

**Modes:** `sample` shows the rows that most need a look and is stamped after one sitting (the next sitting brings others). `full` reaches every row, 3 a sitting. `agent` is done from the data by Mode C and is shown only when it left a flag.

**Never show a backlog or lateness:** no count of due reviews, no days overdue, no "N more". Never stack several reviews in one message.

## Mode A: `/pfc-review` in chat

1. Get the form: `python3 automations/scripts/review_forms.py` (`--id <id>` for a named one, due or not). `null` means nothing is up: print exactly `No reviews due right now.` and stop.
2. If the daily sync is off (`PFC_DAILY_SYNC` is not `1` in `.env`) and `python3 automations/scripts/review_forms.py --agent-due` lists any, do the first one as in Mode C before showing the form. Nothing else runs them.
3. Show the form in one message: the label and `intro`, each `choices` section as a numbered table (`# | Item | Detail | Options`) with its hint, each `prompt` as a question. Say the user can answer by number ("1 keep, 2 drop"), skip any row, or say "skip this review" to stamp it unchanged.
4. Apply the reply with Mode B, using the ids of the rows you showed.
5. Offer the next one only if the user asks for more.

## Mode B: `/pfc-review <id> answers <json> [unattended]`

The answers object is in the script's docstring. **Ask nothing:** the user answered already, and with `unattended` nobody is there. Carry out every answer, drops and renames included. A blank row or prompt is not an answer. An answer that does not fit its row (likely misread handwriting) is skipped and listed at the end, never guessed.

1. Run `review_forms.py --id <id>` so every row id resolves to its record.
2. Apply each answer:

| Review | Answer → what to write |
|---|---|
| any review, row `flag` | Do it → carry out what the flag's sentence proposes. Not now → nothing |
| `not-moving` | `python3 automations/scripts/not_moving.py --apply '<answers JSON>'` first, then the procedure below |
| `stale-task-triage` | Keep → nothing. This week → `urgency: high` and a `deadline` of this Friday. Park → `deferred: true` with the note (or "parked in review") as `deferred_reason`. Drop → `/pfc-revive`'s `pause_archive`. Log each change in `data/revive-events.ndjson` the way `/pfc-revive` does |
| `tasks-missing-area` | Agent-run (Mode C). A note names the area → set `area` |
| `values-alignment` | The note's values → `values` on the project (names from `1-values/values.md`) |
| `habit-rate` | The procedure below |
| `day-trend-peek` | Looks fine → nothing. Worth a look → `/pfc-analyze-trends` on the last 7 days (and the note), the finding in two lines |
| `hypotheses-review` | Still testing → `last_reviewed` today. It holds → graduate to a finding (`data/AGENTS.md`). Doesn't hold → `status: resolved-rejected` with the note |
| `life-wheel` | The procedure below |
| `vision-activation` | Lean in → a focus or project for it (`/pfc-focus`). Let rest → nothing, resting is a valid state. Reword → the note becomes the vision's title in its `3-visions/` file. Retire → per `3-visions/README.md` |
| `household-status` | Green / Yellow / Red → `python3 automations/scripts/web_write.py set-room <row id> <light> [note:<text>]`; a red gets a task. The `rooms` prompt → the first record in `2-areas/_data/household-status.ndjson` (`{date, ratings, notes}`) |
| `insights-review` | Archive → `status: archived`. Make a task → `/pfc-add-task` from it, then `status: graduated`, `graduated_to`, `graduated_date` |
| `findings-alignment` | Superseded → `status: superseded`, `superseded_by` from the note (a new finding if needed) |
| `trend-analysis` | Try to change → one small task for the next month, from the note if there is one. Fine, Ignore → nothing |
| `revive-outcomes` | Still open → `still_open`, Done → `completed`, Dropped → `archived`, Slipped again → `re_slipped`: set `outcome` and `outcome_checked` on the event (`/pfc-revive` § outcomes) |
| `usage-audit` | Use it → nothing. Less often, Change it, Cut it → make the change, and log it as `/pfc-usage-audit` describes |
| `focus-repick` | Per `/pfc-focus` § QUARTERLY RE-PICK. The `new-focuses` prompt → `/pfc-focus` add, the user's words as the title |
| `vision-brainstorm` | Make it a vision or project → draft it with `/pfc-vision-brainstorm` and show it before writing (when unattended, leave it raw and say so). Later → leave it raw. Drop → `status: dropped`. Each line of `wants` → a new raw capture, the user's words |
| `strengths-refresh` | No change → nothing. Yes → the note goes into `0-me/profile.md` (or the deeper `0-me/` file it belongs to) |
| `yearly-look-back`, `yearly-values`, `yearly-areas`, `yearly-visions`, `yearly-direction` | Each note, word for word, under its question in `notes/yearly/<year reviewed>.md` (create it). Change on `values` or `statements` → edit `1-values/values.md` or the named area's `statement.md` as the note says. After `yearly-direction` → `/pfc-yearly-checkin` writes the rest of the note |

3. Finish: `python3 automations/scripts/review_forms.py --finish <id> --shown <the row ids the form showed, comma-separated>`. It stamps the review, or records the rows of a full pass that has more, through `web_write.py`, which commits and pushes the ledger. If that refuses (its JSON says why), set `last_done` to today on the row with the `jq` temp-file pattern.
4. Commit the files the answers changed: `checkin: review <id> YYYY-MM-DD`, then push. No confirmation needed.
5. Render if `TRELLO_DASHBOARD_BOARD_ID` is set: `python3 automations/scripts/trello_render.py 2>&1 || echo "🟡 render failed (non-blocking)"`.
6. One line per change (`🟢 <item> → <what changed>`) and per skipped answer (`🟡 <item> → skipped: <why>`).

NDJSON writes use the `jq` temp-file pattern from the owning folder's `AGENTS.md`. `config/habit_schema.yaml` is YAML: edit it with the file tools.

## Mode C: `/pfc-review agent-run`

Run by the daily sync (step 8, when it is on) or by hand. Nobody is there, so ask nothing. For each id from `review_forms.py --agent-due`, in order:

1. Do its work:

   | Review | Alone, from the data | What becomes the flag |
   |---|---|---|
   | `tasks-missing-area` | Set `area` on each open task with none, inferred from its words. One that can't be told stays as it is | Never |
   | `day-trend-peek` | The last 7 rated days against the 30 before | A clear change worth a look |
   | `trend-analysis` | `/pfc-analyze-trends` over 30 days | A red trend and one small step to try, as a question |
   | `hypotheses-review` | Set `last_reviewed` on each one the data speaks to; draft the finding when the bar is met; archive nothing | "N hypotheses need your call." (the form then shows them) |
   | `usage-audit` | `/pfc-usage-audit`; carry out only what needs no yes | The one change that needs a yes |

2. **Finished** → `python3 automations/scripts/web_write.py stamp-review <id>`. **Could not run** → put back any half-written file (`git checkout -- <path>`), do not stamp, and record it with `web_write.py review-failed <id>`: it is tried again next time, and the third such day leaves a flag by itself.
3. Something needs the user → `web_write.py review-flag <id> "<one sentence>"`, after the stamp (a stamp clears a flag). One line, at most 300 characters, no dollar amounts, worded so "Do it" can be carried out without another question. At most one flag per run.
4. Commit that review's other files by explicit path and push **before** starting the next: the daily sync has a time limit.

Then, for the weekly review, run `python3 automations/scripts/not_moving.py`; when its first row says "Try this:", write a better change for it as `not-moving` below says, and commit `data/not-moving.json`. Print one line per review: `🟢 <label> → done`, `🟡 <label> → flagged: <sentence>`, `🔴 <label> → failed, tried again next time: <why>`.

## Procedures the answers use

Why these are built this way: [`docs/habit-mechanics.md`](../../../docs/habit-mechanics.md).

### `habit-rate` — the habit review

First come measured habits that were green 4 weeks running and are below `ramp.target`; then the hand-rated habits' area items, oldest answer first. A red measured habit is not here: "Not moving" offers it a change.

- **Next step** → raise `frequency` by 1 (or to the note's number), never above `ramp.target`. Going up always needs this tap.
- **Then the automatic step down:** a habit with a `ramp` block, one red week and `frequency > ramp.starter` goes down by 1 without asking; report it in one line ("Guitar stepped 2 → 1/week"). The response to "too much" is lower the bar, and asking permission to fall adds a decision at the worst moment.
- A hand item's answer is appended like a life-area answer below: Green → `good`, Yellow → `okay`, Red → `rough`.

### `not-moving` — one thing, one change

The rule: before dropping something, make sure it was really tried. The script picks the item and decides whether it gets a trial, a change, or the choice to drop; never add a second item.

When its row says "Try this:", read that item's own records (tasks, landing, earlier `what-works` rows) and write one better change if you can: concrete, 10 minutes or less to start, at a place and time the user already is. Save it with `not_moving.py --words <row id> "<change>"`.

After `--apply`:

- **Try it on a change** → make the change it names now (a habit's `frequency`, a focus's `landing`, a smaller next task).
- **Try it on a trial** → nothing changes yet. Offer to do the first one together now, one step at a time, then run `not_moving.py --walked <ww id>`; otherwise the next session offers it (`scripts/hook-missing-checkin.sh`).
- **A `DROP` line** → a focus or project: park or retire it (ask which); a habit: move it to `deprecated_habits`; a feature: say how to switch it off.
- **A `SKIPPED` line** → tell the user it was not saved, and why.

Commit the changed files (`data/what-works.ndjson`, `data/focus-checkins.ndjson`, `data/not-moving.json`, `4-focus/_data/focus.ndjson`, `5-projects/_data/projects.ndjson`) with `review: not moving [date]`.

### `life-wheel` — the area check-in

Each area can carry items in `2-areas/_data/area-items.ndjson` (`config/area_item_schema.yaml`); their lights decide the area's light (`automations/scripts/area_items.py`). The form asks the 3 oldest answers, each with its last answer and age. Items with a `source` light themselves and are never asked, and an item a hand-rated habit uses is asked in the habit review instead.

1. **Append each answer** (`good`, `okay` or `rough`; the note may be empty):

   ```bash
   TODAY=$(TZ="${LOCAL_TZ:-America/Denver}" date '+%Y-%m-%d')
   ITEM="<item_id>"; ANSWER="<good|okay|rough>"; NOTE="<note or empty>"
   jq -cn --arg d "$TODAY" --arg i "$ITEM" --arg a "$ANSWER" --arg n "$NOTE" \
     '{date:$d, item_id:$i, answer:$a} + (if $n == "" then {} else {note:$n} end)' \
     >> 2-areas/_data/area-checkins.ndjson
   ```

2. **An area with no items** (Green / Yellow / Red rows) → `python3 automations/scripts/web_write.py set-area <area_key> <green|yellow|red> [note:<text>]`. With no rating on file yet, write the first record of `2-areas/_data/life-wheel.ndjson` (`{date, ratings, notes}`) from the answers.
3. **Ended items** (the script marks them `ended`): in chat, ask once "<title> ended on <date>. Retire it?" and on yes set `active` to `false`.
4. **Corrections** (hours, weight, question, a new item) go to `area-items.ndjson`, shown to the user as the literal before and after first.
5. In Mode A, when the user wants the whole picture, show `python3 automations/scripts/area_items.py`, every area worst first.

## Adding a review

One ledger row (`id`, `label`, `tier`, `cadence_days`, `mode`, `last_done: "2000-01-01"`), a form in `build_form` in `review_forms.py`, and a row in the apply table above. `test_review_forms.py` fails when either of the last two is missing. Example: a monthly budget check, with one row per budget line over plan. Get the amounts from your budgeting tool, change them there only after a yes, and store no money data in this repo.

## Out of scope

Running several reviews in one message, and re-doing a workflow that belongs to an owning skill.
