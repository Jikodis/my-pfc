# Agents — focus folder

Folder-scoped operational rules for the **Focus** layer (VAVFPTH position 4, between Visions and Projects). Cross-cutting rules live in the repo-root `AGENTS.md`.

## File summary

| Path | Shape | Mutability |
|---|---|---|
| `_data/focus.ndjson` | One Current Focus per line (tier · area · status · habits · landing) | Mutable in place (`parked`, `tier`, `retired_date`; `status` is written only by `focus_status.py --write`); managed by `/pfc-focus` |

Schema: `config/focus_schema.yaml`. Slots and caps: `config/focus.yaml`. Validated by `scripts/validate.sh`.

## The model

- **Three tiers** (`config/focus.yaml`): 🧱 **Foundations** (soft ~4 — always-on keystones), 🎯 **Active Pursuits** (this quarter's push, **one per slot**), 🎧 **Currently Consuming** (per-medium: book 1 · podcast 3 · audiobook 1).
- **Traffic light** `status`: **DERIVED** by `automations/scripts/focus_status.py` as the **average of every vehicle's share**: a measured habit's trailing-28-day rate, a hand-rated habit's set light and a project's light (green 1, yellow 0.5, red 0) — 🟢 ≥70% · 🟡 40–69% · 🔴 <40%. Red means **not happening**; a deliberate stop is `parked: true` (holds no slot, and is exempt from the forcing function).
- **Vehicles** `habits: [...]` and optional `projects: [...]`: each counts equally in the light. At least one is required for every active foundation/pursuit (validated); `consuming` may have none, and then keeps the light set by hand.
- **Slots** (`slot`, limits in `config/focus.yaml`, logic in `automations/scripts/focus_slots.py`): `always_on`, `takes_turns` and `small_moments` hold one live pursuit each; `scheduled` (a class or lesson on the calendar) has no limit. A new pursuit replaces the one in its slot. The validator fails on an overfull slot and warns on a pursuit with none.
- **Turns**: interests that share `takes_turns` go one at a time. The one on has `turn_ends`; the others are `parked: true` with `rests_until`, in order, and their projects rest with them. A turn never swaps by itself: the weekly `not-moving` review asks, and "4 more weeks" is an answer. On Sundays the web page shows one line for the next one: 10 minutes of something you already know.
- **Parked and resting focuses are on no list**: only one folded line on the web page (with Unpark) and `/pfc-focus`.
- **Not moving** (`automations/scripts/not_moving.py`): once a week, one thing that is not moving and one change to try. Nothing is suggested for dropping until it was really tried.
- **Impact / urgency**: `high|medium|low` each, rendered as a two-letter code (`AA`…`CC`, impact first) that sorts every focus surface.
- **Horizon**: a quarter. Re-picked quarterly; the `quarter` field is `YYYY-QN`.
- **Area backbone**: every focus names exactly one `area` matching a `2-areas/` folder. The optional `link` points at the nearest real parent (vision slug / habit id / project id) — one hop up, recorded only when real, never invented.
- **Landing** (`landing`): the *when / where / trigger* — anchored to an already-running state plus a place and a starting ritual, not a bare clock time. A pursuit with no landing is a wish; the reviews flag it.
- **Graduation**: a pursuit that has become automatic → move `tier` to `foundation` (frees a pursuit slot). Finished or abandoned → set `retired_date`.

## Hard rules

1. **All structured writes go through `jq`** with the atomic temp pattern: `… > data/.jq_update.tmp && mv data/.jq_update.tmp 4-focus/_data/focus.ndjson`. Never a raw append or a `sed` edit.
2. **Slots are enforced on add and by the validator.** Before adding a `pursuit`, run `focus_slots.py`; when its slot is taken, name the one that holds it and have the user retire, park, or graduate it, or let the new one wait its turn. The Trello render shows everything and warns 🟡 on an overfull slot — never silent-truncate.
2b. **Never hand-edit `status`.** It is derived; `focus_status.py --write` overwrites it on every check-in. To stop a focus deliberately, set `parked: true`.
3. **Date stamps use the local timezone**: `TZ="${LOCAL_TZ:-America/Denver}" date '+%Y-%m-%d'` for `created` and `retired_date`, and the same clock for deriving `quarter`.
4. **Retired records stay in the file.** Set `retired_date`; do not delete lines. History is what makes the quarterly re-pick honest.

## See also

- Repo-root [`AGENTS.md`](../AGENTS.md) § Area → Vision → Focus → Habit.
- [`docs/data-model.md`](../docs/data-model.md) — full field reference.
- [`README.md`](README.md) — human-facing intro.
