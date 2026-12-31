"""Unit tests for pfc_writes: the task, habit, and focus mutations every writer shares."""

from __future__ import annotations

import pytest

from pfc_writes import (choose_task, complete_task, drop_task, log_habit, rate_day, retire_anchor, set_parked,
                        set_project, set_rating, skip_suggestion, stamp_review, store_menu, unchoose_task)

TODAY = "2025-09-10"


def _task(task_id="task-20250901-001", **overrides):
    base = {"id": task_id, "status": "open", "description": "Book a checkup", "created": "2025-09-01"}
    base.update(overrides)
    return base


def _focus_day(date=TODAY, critical=None, bonus=None, completed=None, bonus_completed=False):
    return {"date": date, "critical": critical or [], "bonus": bonus,
            "completed": completed if completed is not None else [], "bonus_completed": bonus_completed}


# ---------------------------------------------------------------- complete_task

def test_complete_task_marks_done_and_appends_event():
    tasks, events = [_task()], []
    status, info = complete_task(tasks, events, "task-20250901-001", TODAY, "web")
    assert status == "completed"
    assert tasks[0]["status"] == "done"
    assert tasks[0]["completed"] == TODAY
    assert events == [{"task_id": "task-20250901-001", "event": "completed", "timestamp": TODAY, "source": "web"}]
    assert info == {"title": "Book a checkup", "email_linked": False}


def test_complete_task_uses_the_source_it_is_given():
    events = []
    complete_task([_task()], events, "task-20250901-001", TODAY, "trello")
    assert events[0]["source"] == "trello"


def test_complete_task_already_done_changes_nothing():
    tasks = [_task(status="done", completed="2025-09-02")]
    events = []
    status, info = complete_task(tasks, events, "task-20250901-001", TODAY, "web")
    assert status == "already_done"
    assert tasks[0]["completed"] == "2025-09-02"
    assert events == []
    assert info == {"title": "Book a checkup", "email_linked": False}


def test_complete_task_unknown_id_changes_nothing():
    tasks, events = [_task()], []
    status, info = complete_task(tasks, events, "task-19990101-001", TODAY, "web")
    assert status == "unknown"
    assert tasks == [_task()]
    assert events == []
    assert info == {"title": "", "email_linked": False}


def test_complete_task_email_linked_when_thread_id_is_a_non_empty_string():
    status, info = complete_task([_task(source_email_thread_id="thread-0001")], [], "task-20250901-001", TODAY, "web")
    assert status == "completed"
    assert info["email_linked"] is True


def test_complete_task_not_email_linked_for_null_or_empty_thread_id():
    for value in (None, "", 42):
        _, info = complete_task([_task(source_email_thread_id=value)], [], "task-20250901-001", TODAY, "web")
        assert info["email_linked"] is False, value


def test_complete_task_mutates_the_lists_in_place():
    tasks, events = [_task()], []
    ids = (id(tasks), id(events))
    complete_task(tasks, events, "task-20250901-001", TODAY, "web")
    assert (id(tasks), id(events)) == ids
    assert len(tasks) == 1 and len(events) == 1


# ---------------------------------------------------------------- log_habit

def test_log_habit_appends_a_completed_row():
    logs = [{"habit_id": "morning-walk", "date": "2025-09-09", "completed": True, "source": "manual"}]
    assert log_habit(logs, "morning-walk", TODAY, "web") == "logged"
    assert logs[-1] == {"habit_id": "morning-walk", "date": TODAY, "completed": True, "source": "web"}
    assert len(logs) == 2


def test_log_habit_is_idempotent_per_habit_and_date():
    logs = []
    assert log_habit(logs, "morning-walk", TODAY, "web") == "logged"
    assert log_habit(logs, "morning-walk", TODAY, "trello") == "already_logged"
    assert len(logs) == 1


def test_log_habit_another_habit_or_date_still_logs():
    logs = [{"habit_id": "morning-walk", "date": TODAY, "completed": True, "source": "manual"}]
    assert log_habit(logs, "read-15-min", TODAY, "web") == "logged"
    assert log_habit(logs, "morning-walk", "2025-09-11", "web") == "logged"
    assert len(logs) == 3


def test_log_habit_a_missed_row_is_updated_in_place():
    logs = [{"habit_id": "morning-walk", "date": TODAY, "completed": False, "source": "evening-checkin"}]
    assert log_habit(logs, "morning-walk", TODAY, "web") == "updated"
    assert logs == [{"habit_id": "morning-walk", "date": TODAY, "completed": True, "source": "web"}]


def test_log_habit_a_skipped_row_loses_the_skip_and_counts():
    logs = [{"habit_id": "morning-walk", "date": TODAY, "completed": False, "skipped": True,
             "skip_reason": "sick", "source": "evening-checkin"}]
    assert log_habit(logs, "morning-walk", TODAY, "trello") == "updated"
    assert logs == [{"habit_id": "morning-walk", "date": TODAY, "completed": True, "source": "trello"}]


def test_log_habit_a_completed_row_is_left_alone():
    row = {"habit_id": "morning-walk", "date": TODAY, "completed": True, "source": "manual"}
    logs = [dict(row)]
    assert log_habit(logs, "morning-walk", TODAY, "web") == "already_logged"
    assert logs == [row]


def test_log_habit_no_row_appends_one():
    logs = [{"habit_id": "morning-walk", "date": "2025-09-09", "completed": False, "source": "manual"}]
    assert log_habit(logs, "morning-walk", TODAY, "web") == "logged"
    assert len(logs) == 2
    assert logs[0]["completed"] is False


# ---------------------------------------------------------------- set_parked

def _focus(focus_id="focus-20250706-001", **overrides):
    base = {"id": focus_id, "tier": "pursuit", "title": "Learn an instrument", "status": "red", "parked": False}
    base.update(overrides)
    return base


def test_set_parked_parks_and_unparks():
    focus = [_focus()]
    assert set_parked(focus, "focus-20250706-001", True) == ("updated", {"title": "Learn an instrument"})
    assert focus[0]["parked"] is True
    assert set_parked(focus, "focus-20250706-001", False) == ("updated", {"title": "Learn an instrument"})
    assert focus[0]["parked"] is False


def test_set_parked_unchanged_when_the_value_already_matches():
    focus = [_focus(parked=True)]
    assert set_parked(focus, "focus-20250706-001", True) == ("unchanged", {"title": "Learn an instrument"})
    assert focus[0] == _focus(parked=True)


def test_set_parked_treats_a_missing_field_as_not_parked():
    record = _focus()
    del record["parked"]
    focus = [record]
    assert set_parked(focus, "focus-20250706-001", False) == ("unchanged", {"title": "Learn an instrument"})
    assert "parked" not in record
    assert set_parked(focus, "focus-20250706-001", True) == ("updated", {"title": "Learn an instrument"})
    assert record["parked"] is True


def test_set_parked_unknown_id():
    focus = [_focus()]
    assert set_parked(focus, "focus-19990101-001", True) == ("unknown", {"title": ""})
    assert focus == [_focus()]


def test_set_parked_a_retired_focus_is_unknown():
    focus = [_focus(retired_date="2025-08-01")]
    assert set_parked(focus, "focus-20250706-001", True) == ("unknown", {"title": ""})
    assert focus == [_focus(retired_date="2025-08-01")]


def test_set_parked_leaves_other_records_alone():
    other = _focus("focus-20250706-002", title="Learn a language")
    focus = [_focus(), other]
    set_parked(focus, "focus-20250706-001", True)
    assert other == _focus("focus-20250706-002", title="Learn a language")


# ---------------------------------------------------------------- drop_task

def test_drop_task_logs_a_deleted_event_and_names_the_record_to_remove():
    tasks, events = [_task("task-20250901-000"), _task()], []
    status, info = drop_task(tasks, events, "task-20250901-001", TODAY, "web")
    assert status == "dropped"
    assert info == {"title": "Book a checkup", "email_linked": False, "index": 1, "archive": None}
    assert events == [{"task_id": "task-20250901-001", "event": "deleted", "timestamp": TODAY, "source": "web",
                       "note": "Dropped: won't do."}]
    # Removing the record is the file layer's job, so its line goes with it.
    assert len(tasks) == 2


def test_drop_task_refuses_a_done_task():
    tasks, events = [_task(status="done", completed="2025-09-02")], []
    status, info = drop_task(tasks, events, "task-20250901-001", TODAY, "web")
    assert status == "not_open"
    assert events == []


def test_drop_task_unknown_id():
    events = []
    status, info = drop_task([_task()], events, "task-19990101-001", TODAY, "web")
    assert status == "unknown" and events == []


def test_drop_task_email_linked():
    _, info = drop_task([_task(source_email_thread_id="thread-0001")], [], "task-20250901-001", TODAY, "web")
    assert info["email_linked"] is True


def test_drop_task_named_by_an_older_record_hands_back_an_archive_copy():
    focus = [_focus_day(date="2025-09-05", bonus="task-20250901-001")]
    _, info = drop_task([_task()], [], "task-20250901-001", TODAY, "web", focus)
    assert info["archive"] == {**_task(), "dropped": TODAY}


@pytest.mark.parametrize("field", ["menu", "back", "chosen", "skipped"])
def test_drop_task_ever_on_a_menu_hands_back_an_archive_copy(field):
    # Every id a record names must still resolve (scripts/validate.sh step 6b).
    focus = [{"date": "2025-09-05", field: ["task-20250901-001"]}]
    _, info = drop_task([_task()], [], "task-20250901-001", TODAY, "web", focus)
    assert info["archive"] == {**_task(), "dropped": TODAY}


# ---------------------------------------------------------------- rate_day

def test_rate_day_fills_a_row_the_health_fetch_wrote():
    days = [{"date": TODAY, "health": {}}]
    assert rate_day(days, TODAY, 4, 3, 5, None) == "updated"
    assert days[-1]["rating"] == 4 and days[-1]["health"] == {}


def test_rate_day_rounds_to_the_nearest_whole_number():
    days = []
    rate_day(days, TODAY, 4, 4, 3, None)
    assert days[-1]["rating"] == 4
    rate_day(days, "2025-09-11", 3, 3, 4, None)
    assert days[-1]["rating"] == 3


def test_rate_day_refuses_a_rated_day():
    days = [{"date": TODAY, "rating": 2}]
    assert rate_day(days, TODAY, 3, 3, 3, None) == "already_rated"
    assert days == [{"date": TODAY, "rating": 2}]


def test_rate_day_keeps_unasked_fields_null_or_untouched():
    days = [{"date": TODAY, "hyperfocused": True, "exercised": True}]
    rate_day(days, TODAY, 3, 3, 3, None)
    assert days[-1]["hyperfocused"] is True and days[-1]["exercised"] is True
    assert "sick" not in days[-1] and "notes" not in days[-1]
    fresh = []
    assert rate_day(fresh, TODAY, 3, 3, 3, False) == "added"
    assert fresh[-1]["sick"] is None and fresh[-1]["notes"] is None and fresh[-1]["exercised"] is None
    assert fresh[-1]["hyperfocused"] is False


# ---------------------------------------------------------------- the task menu

MENU = {"menu": ["t1", "t2"], "back": ["b1"]}


def _day(**over):
    return {"date": TODAY, "menu": ["t1", "t2"], "back": ["b1"], "chosen": [], "skipped": [], **over}


def test_store_menu_saves_once_and_the_first_save_wins():
    focus = []
    assert store_menu(focus, TODAY, MENU) == "added" and focus == [_day()]
    assert store_menu(focus, TODAY, {"menu": ["t9"], "back": []}) == "unchanged" and focus == [_day()]


def test_store_menu_on_an_older_record_keeps_what_it_holds():
    focus = [{**_focus_day(critical=["t7"]), "skipped": ["t8"]}]
    assert store_menu(focus, TODAY, MENU) == "updated"
    assert focus[0]["critical"] == ["t7"] and focus[0]["skipped"] == ["t8"] and focus[0]["menu"] == ["t1", "t2"]


def test_choosing_saves_the_menu_and_a_second_tap_changes_nothing():
    focus = []
    assert choose_task(focus, TODAY, "t2", MENU) == "chosen" and focus == [_day(chosen=["t2"])]
    assert choose_task(focus, TODAY, "t2", MENU) == "unchanged"


def test_choosing_a_task_that_is_not_on_the_menu_leaves_the_rows_alone():
    focus = []
    choose_task(focus, TODAY, "t9", MENU)
    assert focus == [_day(chosen=["t9"])]


def test_choosing_a_skipped_task_brings_it_back():
    focus = [_day(skipped=["t1"])]
    assert choose_task(focus, TODAY, "t1", MENU) == "chosen"
    assert focus == [_day(chosen=["t1"])]


def test_unchoose_puts_the_task_back_on_the_menu():
    focus = [_day(chosen=["t1", "t2"])]
    assert unchoose_task(focus, TODAY, "t1") == "unchosen" and focus == [_day(chosen=["t2"])]
    assert unchoose_task(focus, TODAY, "t1") == "unchanged"
    assert unchoose_task([], TODAY, "t1") == "unchanged"


# ---------------------------------------------------------------- stamp_review

def test_stamp_review():
    ledger = [{"id": "a", "last_done": "2025-01-01"}]
    assert stamp_review(ledger, "a", TODAY) == "stamped" and ledger[0]["last_done"] == TODAY
    assert stamp_review(ledger, "a", TODAY) == "unchanged"
    assert stamp_review(ledger, "b", TODAY) == "unknown"


# ---------------------------------------------------------------- skip_suggestion

def test_skip_suggestion_saves_the_menu_for_a_day_with_none():
    focus = []
    assert skip_suggestion(focus, TODAY, "t1", MENU) == "added" and focus == [_day(skipped=["t1"])]


def test_skip_suggestion_adds_once_and_takes_the_task_off_chosen():
    focus = [_day(chosen=["t1"])]
    assert skip_suggestion(focus, TODAY, "t1", MENU) == "updated"
    assert focus == [_day(skipped=["t1"])]
    assert skip_suggestion(focus, TODAY, "t1", MENU) == "unchanged"


# ---------------------------------------------------------------- set_rating

SNAPSHOT = {"date": "2025-06-03", "ratings": {"career": "green", "health": "red"},
            "notes": {"health": "Not enough sleep."}, "logged_at": "2025-06-03T09:00:00-0600"}
NOW = "2025-09-10T08:00:00-0600"


def test_set_rating_appends_a_snapshot_that_keeps_every_other_key_and_note():
    rows = [dict(SNAPSHOT)]
    assert set_rating(rows, "career", "yellow", None, TODAY, NOW) == "added"
    assert rows[0] == SNAPSHOT
    assert rows[1] == {"date": TODAY, "ratings": {"career": "yellow", "health": "red"},
                       "notes": {"health": "Not enough sleep."}, "logged_at": NOW}


def test_set_rating_sets_and_clears_a_note():
    rows = [dict(SNAPSHOT)]
    set_rating(rows, "career", "green", "Promotion talk.", TODAY, NOW)
    assert rows[-1]["notes"] == {"health": "Not enough sleep.", "career": "Promotion talk."}
    set_rating(rows, "health", "red", "", TODAY, NOW)
    assert rows[-1]["notes"] == {"career": "Promotion talk."}


def test_set_rating_unknown_key_and_no_change():
    rows = [dict(SNAPSHOT)]
    assert set_rating(rows, "pets", "green", None, TODAY, NOW) == "unknown"
    assert set_rating(rows, "career", "green", None, TODAY, NOW) == "unchanged"
    assert set_rating(rows, "health", "red", "Not enough sleep.", TODAY, NOW) == "unchanged"
    assert len(rows) == 1
    assert set_rating([], "career", "green", None, TODAY, NOW) == "unknown"


def test_set_rating_twice_in_one_day_updates_that_day_snapshot():
    rows = [dict(SNAPSHOT)]
    set_rating(rows, "career", "yellow", None, TODAY, NOW)
    assert set_rating(rows, "health", "yellow", None, TODAY, "2025-09-10T09:00:00-0600") == "updated"
    assert len(rows) == 2
    assert rows[1]["ratings"] == {"career": "yellow", "health": "yellow"}
    assert rows[1]["logged_at"] == "2025-09-10T09:00:00-0600"


# ---------------------------------------------------------------- retire_anchor

def test_retire_anchor():
    rows = [{"id": "ground-1", "title": "A", "status": "active", "retired_date": None}]
    assert retire_anchor(rows, "ground-1", TODAY) == "retired"
    assert rows[0]["status"] == "retired" and rows[0]["retired_date"] == TODAY
    assert retire_anchor(rows, "ground-1", "2025-09-11") == "unchanged"
    assert rows[0]["retired_date"] == TODAY
    assert retire_anchor(rows, "ground-2", TODAY) == "unknown"


# ---------------------------------------------------------------- set_project

def test_set_project_switches_between_active_and_parked():
    rows = [{"id": "p", "name": "P", "active": False, "status": "parked", "critical": True}]
    assert set_project(rows, "p", True) == "updated"
    assert rows[0]["active"] is True and rows[0]["status"] == "active"
    assert set_project(rows, "p", True) == "unchanged"
    assert set_project(rows, "p", False) == "updated"
    assert rows[0]["active"] is False and rows[0]["status"] == "parked" and "critical" not in rows[0]


def test_set_project_refuses_closed_projects_and_unknown_ids():
    rows = [{"id": "d", "active": False, "status": "done"}, {"id": "x", "active": False, "status": "dropped"}]
    assert set_project(rows, "d", True) == "closed"
    assert set_project(rows, "x", False) == "closed"
    assert set_project(rows, "nope", True) == "unknown"
    assert rows[0]["status"] == "done"


def test_the_third_failed_day_of_an_agent_review_leaves_a_flag():
    from pfc_writes import review_failed
    ledger = [{"id": "usage-audit", "label": "Usage audit", "mode": "agent"}]
    assert [review_failed(ledger, "usage-audit", f"2025-09-0{d}") for d in (1, 2, 2, 3)] == ["saved", "saved", "unchanged", "flagged"]
    assert ledger[0]["flag"].startswith("Usage audit could not run")
