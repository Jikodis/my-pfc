"""habit_kinds: measured or hand-rated, a day's state, and the hand-rated line."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import derive_calendar_habits
import derive_sleep_habit
import derive_workout_habits
import focus_status
import habit_kinds
import home_data
from area_items import habit_light
from habit_kinds import NO_DATA, state

DINNER = {"id": "family-dinner", "short": "Family dinner", "scored": False, "item": "item-family-dinner", "frequency": 5}
WALK = {"id": "morning-walk", "frequency": 7, "started": "YYYY-MM-DD"}
SCHEMA = {"daily_habits": [WALK, DINNER], "monthly_habits": []}


def test_kinds_and_started():
    assert habit_kinds.kind(WALK) == "measured" and habit_kinds.kind(DINNER) == "hand"
    assert habit_kinds.hand_habits(SCHEMA) == [DINNER]
    assert habit_kinds.hand_habits({"daily_habits": [{**DINNER, "active": False}]}) == []
    assert habit_kinds.started(WALK) is None and habit_kinds.started({"started": "2025-01-02"}) == "2025-01-02"


def test_feed_sources_match_the_derivers():
    assert habit_kinds.FEED_SOURCES == {m.SOURCE for m in (derive_sleep_habit, derive_workout_habits, derive_calendar_habits)}


def test_state_words():
    assert state({"completed": True}) == "done"
    assert state({"completed": False, "skipped": True, "skip_reason": NO_DATA, "source": "fitbit-derived"}) == "no_data"
    assert state({"completed": False, "source": "fitbit-derived"}) == "not_done"
    assert state(None) == state({"completed": False, "source": "chat"}) == "not_yet"


def test_hand_habit_shows_the_light_you_set_and_its_age():
    checkins = [{"item_id": "item-family-dinner", "date": "2025-01-10", "answer": "okay"}]
    assert home_data.hand_habit_of_day("2025-01-15", checkins, SCHEMA) == {
        "id": "family-dinner", "title": "Family dinner", "light": "yellow",
        "set_on": "2025-01-10", "age": "set 5 days ago"}
    unrated = home_data.hand_habit_of_day("2025-01-15", [], SCHEMA)
    assert unrated["light"] is None and unrated["age"] is None
    assert home_data.hand_habit_of_day("2025-01-15", [], {"daily_habits": [WALK]}) is None


def _focus(**more):
    return {"id": "focus-1", "title": "F", "impact": "high", "urgency": "high", **more}


def _days(habit, done, start=1, n=28):
    return [{"habit_id": habit, "date": f"2025-01-{d:02d}", "completed": True} for d in range(start, start + done)]


def test_focus_light_is_the_average_of_every_vehicle():
    f = _focus(habits=["morning-walk", "family-dinner"], projects=["proj-a"])
    row, = focus_status.compute([f], _days("morning-walk", 28), [], SCHEMA, "2025-01-28",
                                project_lights={"proj-a": ("red", "20 days since anything moved")},
                                hand_lights={"family-dinner": "yellow"})
    assert row["rate"] == (1.0 + 0.5 + 0.0) / 3 and row["status"] == "yellow"
    assert row["primary"]["habit_id"] == "morning-walk"


def test_a_vehicle_with_no_light_yet_is_left_out_and_nothing_to_average_is_unknown():
    row, = focus_status.compute([_focus(habits=["family-dinner"])], [], [], SCHEMA, "2025-01-28",
                                hand_lights={"family-dinner": None})
    assert row["status"] == "unknown" and row["rate"] is None and row["weeks_red"] == 0
    row, = focus_status.compute([_focus(habits=[], status="green")], [], [], SCHEMA, "2025-01-28")
    assert row["status"] == "green"  # no vehicle at all keeps the light set by hand


def test_no_data_days_come_off_an_area_items_pace():
    logs = _days("morning-walk", 10) + [
        {"habit_id": "morning-walk", "date": f"2025-01-{d:02d}", "completed": False, "skipped": True,
         "skip_reason": NO_DATA} for d in range(11, 31)]
    assert habit_light("morning-walk", logs, SCHEMA, "2025-01-30")[0] == "green"
