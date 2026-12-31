# 4 · Focus

The **Focus** layer of VAVFPTH — the quarter-horizon band between **Vision** (years) and **Habit** (a day). It holds the scarce, capped, traffic-lit set of what you're actively pursuing *right now*.

Visions answer *where am I headed*. Habits answer *what's today's rep*. Neither answers *what am I actually on this season* — that's this folder.

- Data: [`_data/focus.ndjson`](_data/focus.ndjson) — one record per active or retired focus. Ships empty; fill it with `/pfc-focus`.
- Managed by `/pfc-focus` (view · add · park · graduate · retire · quarterly re-pick).
- Surfaced in the daily check-in as a read-only trickle, and rendered to the `🎯 Current Focus` Trello list if you use the dashboard.
- Schema: [`../config/focus_schema.yaml`](../config/focus_schema.yaml). Tier caps: [`../config/focus.yaml`](../config/focus.yaml).

## The three tiers

| Tier | What it holds | Cap |
|---|---|---|
| 🧱 Foundations | Always-on keystones — the things that have become automatic and hold everything else up | soft ~4 |
| 🎯 Active Pursuits | This quarter's push — the deliberate, effortful set | **one per slot** |
| 🎧 Currently Consuming | What you're reading / listening to right now | book 1 · podcast 3 · audiobook 1 |

A pursuit takes a **slot** (`config/focus.yaml`; rename them or add your own):

| Slot | Holds | For |
|---|---|---|
| Always on | 1 | the one thing this quarter is about |
| Takes turns | 1 | interests that share the slot, about two months each; the others rest |
| Small moments | 1 | a few minutes at one fixed place |
| Scheduled | no limit | classes and lessons, which the calendar already limits |

The slots are the feature, not a limitation. A list of 20 "focuses" is a list of zero. When something new wants in, the one in its slot is parked, retired, or graduated to a Foundation first. When a turn is over, the weekly "Not moving" review asks whether to swap or stay four more weeks; nothing swaps by itself.

## Traffic light

Every focus carries a `status` that is **derived, never hand-typed**: `automations/scripts/focus_status.py` computes the **average of every vehicle's share**: a measured habit's trailing-28-day rate, a hand-rated habit's set light and a project's light (green 1, yellow 0.5, red 0) — 🟢 ≥70% · 🟡 40–69% · 🔴 <40%. Red means **not happening**. A deliberate stop is `parked: true` (it leaves the lists, frees its slot, and shows in one folded line on the web page): parked focuses are exempt from the two-red-weeks forcing function. Deleting is what makes something silently disappear and then resurface six months later as guilt; parking keeps it honest.

Every active foundation and pursuit also declares `habits: [...]` — its **vehicle habits** from `config/habit_schema.yaml` — or `projects: [...]`, when a project is what moves it. Each one counts equally in the light. The vehicle is what makes the focus measurable; a focus with no vehicle displays green forever while nothing happens. See [`../docs/habit-mechanics.md`](../docs/habit-mechanics.md).

## Not moving

Once a week the `not-moving` review shows one thing that is not moving (a pursuit, a project, a habit, or a feature of this system) and one change to try. Used on fewer than five days, it gets a two-week trial, the first one done together. Used more than that, it gets one change, checked after four weeks. Dropping is only suggested after two changes that did not work, or a year unused. Your answers are kept in `data/what-works.ndjson`.

## Landing — when and where it actually happens

The `landing` field is the *when / where / trigger* for a pursuit: the running state it bends out of, the place, and the ritual that starts it ("after the morning walk, at the kitchen table, headphones on"). Anchor it to something already running rather than a bare clock time — an anchored slot survives a day that runs late; a clock slot doesn't. See [`../docs/calendar-scheduling.md`](../docs/calendar-scheduling.md) § The anchor rule.

**A pursuit with no landing is a wish.** The reviews flag it.

## Graduation and retirement

- A pursuit that has become automatic → move `tier` to `foundation`. This frees a pursuit slot, which is the reward for making something stick.
- Finished or abandoned → set `retired_date`. The record stays in the file as history but drops out of the render and the caps.

## Record shape

Two examples of the shape (both generic — your file starts empty):

```json
{"id":"focus-20250101-001","tier":"pursuit","area":"learning","title":"Learn Spanish","medium":null,"link":{"type":"vision","ref":"conversational-in-a-second-language"},"status":"green","quarter":"2025-Q1","landing":"After the morning walk, at the kitchen table — 20 min of the app, headphones on","habits":["study-spanish"],"impact":"medium","urgency":"medium","parked":false,"created":"2025-01-01","retired_date":null,"notes":null}
{"id":"focus-20250101-002","tier":"consuming","area":"learning","title":"Deep Work","medium":"book","link":null,"status":"green","quarter":"2025-Q1","landing":"Ten pages before bed","habits":[],"impact":"low","urgency":"low","parked":false,"created":"2025-01-01","retired_date":null,"notes":null}
```

Every focus names exactly one `area` matching a folder under `2-areas/` — that's the backbone, and nothing floats. The `link` to a vision, habit, or project is optional: record it only when it's real, one hop up, never invented.

## Cadence

| When | What |
|---|---|
| Daily | Read-only surfacing in the check-in — keeps the list in perception so a pursuit can't quietly go invisible |
| Weekly | Drift check: did anything silently die? Any pursuit missing a landing? |
| Monthly | Shown next to the vision review so the two altitudes are visible together. Informational — no forced swaps |
| Quarterly | The re-pick: keep / ease / pause / retire / graduate each pursuit, refresh landings, bump the `quarter` tag |

## Agent operations

See [`AGENTS.md`](AGENTS.md) at this level for the write rules (jq-only, atomic temp file, cap enforcement, date stamping).
