"""The two kinds of habit, decided once for every surface.

- measured: has a log, so it gets a completion rate. The log comes from a feed (a
  wearable's sleep or workouts, a calendar rule: `auto_derived: true`) or from you (a Log
  button, a Trello tick, chat).
- hand: `scored: false` in config/habit_schema.yaml. Never logged, never given a rate.
  Its light is your newest answer for the area item named by `item:`
  (2-areas/_data/area-checkins.ndjson). For a habit where "how is it going?" is a more
  honest question than "did you do it today?".
"""
from datetime import date

NO_DATA = "no wearable data"
# The `source` each feed writes on its rows (derive_sleep_habit, derive_workout_habits,
# derive_calendar_habits; a test holds them equal). A feed's row is the day's verdict.
FEED_SOURCES = {"fitbit-derived", "health-derived", "calendar-derived"}


def kind(habit):
    """`"hand"` for a `scored: false` habit, else `"measured"`."""
    return "hand" if habit.get("scored") is False else "measured"


def hand_habits(schema):
    """Every active hand-rated habit, daily first, in schema order."""
    habits = [*((schema or {}).get("daily_habits") or []), *((schema or {}).get("monthly_habits") or [])]
    return [h for h in habits if kind(h) == "hand" and h.get("active") is not False]


def started(habit):
    """The habit's start date as YYYY-MM-DD, or None for an unset one or the starter
    schema's `YYYY-MM-DD` placeholder, which would otherwise sort after every date."""
    value = habit.get("started")
    try:
        return date.fromisoformat(str(value)).isoformat() if value else None
    except ValueError:
        return None


def state(row):
    """A day's state from its log row: `done`, `no_data` (the wearable sent nothing),
    `not_done` (a feed's verdict is in, and it was no), else `not_yet`."""
    row = row or {}
    if row.get("completed"):
        return "done"
    if row.get("skip_reason") == NO_DATA:
        return "no_data"
    if row.get("source") in FEED_SOURCES and not row.get("skipped"):
        return "not_done"
    return "not_yet"
