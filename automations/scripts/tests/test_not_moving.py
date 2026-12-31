"""The weekly "Not moving" review: what comes up, what is offered, what is saved."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import feature_use
import not_moving as nm

TODAY = "2025-06-10"


def ago(n):
    return (date.fromisoformat(TODAY) - timedelta(days=n)).isoformat()


def put(repo, rel, rows):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))


def get(repo, rel):
    return [json.loads(line) for line in (repo / rel).read_text().splitlines()]


def done_tasks(repo, project, days):
    put(repo, "6-tasks/_data/tasks.ndjson",
        [{"id": f"t{i}", "project": project, "status": "done", "completed": ago(n)} for i, n in enumerate(days)])


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Guitar has held the shared slot for 40 days and moved 41 days ago; drawing waits."""
    monkeypatch.setattr(feature_use, "FEATURES", [])
    (tmp_path / "config").mkdir()
    (tmp_path / "config/habit_schema.yaml").write_text("daily_habits: []\n")
    (tmp_path / "config/focus.yaml").write_text("input_habits: [sleep-on-time]\n")
    base = {"tier": "pursuit", "slot": "takes_turns", "retired_date": None}
    put(tmp_path, nm.FOCUS, [
        {"id": "f-guitar", "title": "Guitar", "slot_since": ago(40), "turn_ends": "2025-06-30", "projects": ["p-guitar"],
         "parked": False, **base},
        {"id": "f-draw", "title": "Drawing", "rests_until": "2025-07-01", "projects": ["p-draw"], "parked": True, **base}])
    put(tmp_path, nm.PROJECTS, [
        {"id": "p-guitar", "name": "Learn a song", "active": True, "status": "active", "created": ago(90)},
        {"id": "p-draw", "name": "Sketchbook", "active": False, "status": "parked", "created": ago(300)}])
    done_tasks(tmp_path, "p-guitar", [50, 45, 44, 43, 41])
    put(tmp_path, nm.WHAT_WORKS, [])
    put(tmp_path, "data/day-tracking.ndjson", [{"date": ago(400)}])
    return tmp_path


def feature(monkeypatch, days):
    used = {ago(n) for n in days}
    monkeypatch.setattr(feature_use, "FEATURES", [
        ("menu", "Daily", "Choose from the menu", lambda d, w: (sum(1 for u in used if w.has(u)), w.days), True, "x", ago(60))])


def tried(repo, *statuses, item="focus:f-guitar", **more):
    put(repo, nm.WHAT_WORKS, [{"id": f"ww-2025040{i}-001", "date": ago(60), "feature": "Guitar", "item": item, "change": "c",
                               "status": s, "review_on": ago(3), "outcome": None, **more} for i, s in enumerate(statuses, 1)])


def shown(repo):
    return [r["id"] for s in nm.sections(repo, TODAY) for r in s["rows"]]


def states(repo):
    return [(c["item"], c["state"]) for c in nm.candidates(repo, TODAY)]


# ---------------------------------------------------------------- what comes up
def test_an_idle_focus_comes_up_with_one_change_and_a_resting_one_never(repo):
    (c,) = nm.candidates(repo, TODAY)
    assert (c["item"], c["state"], c["idle"]) == ("focus:f-guitar", "change", 40)  # counted from when it took the slot


def test_a_counted_session_is_movement(repo):
    put(repo, nm.CHECKINS, [{"date": ago(3), "focus_id": "f-guitar", "count": 1}])
    assert states(repo) == []


def test_an_idle_project_under_no_focus_comes_up_and_one_under_a_focus_does_not_twice(repo):
    put(repo, nm.PROJECTS, get(repo, nm.PROJECTS) + [
        {"id": "p-shed", "name": "Fix the shed", "active": True, "status": "active", "created": ago(35)}])
    assert states(repo) == [("focus:f-guitar", "change"), ("project:p-shed", "trial")]


def test_a_class_comes_up_after_three_weeks_without_one(repo):
    (repo / "config/habit_schema.yaml").write_text(yaml.safe_dump({"daily_habits": [
        {"id": "yoga", "frequency": 1, "started": ago(100)}]}))
    put(repo, nm.FOCUS, [{"id": "f-yoga", "tier": "pursuit", "title": "Yoga", "slot": "scheduled", "habits": ["yoga"],
                          "slot_since": ago(100), "parked": False, "retired_date": None}])
    put(repo, nm.PROJECTS, [])
    put(repo, nm.HABITS["daily"], [{"habit_id": "yoga", "date": ago(20), "completed": True}])
    assert states(repo) == []
    put(repo, nm.HABITS["daily"], [{"habit_id": "yoga", "date": ago(22), "completed": True}])
    assert [(c["item"], c["evidence"]) for c in nm.candidates(repo, TODAY)] == [("focus:f-yoga", "No class in 22 days.")]


def test_a_habit_comes_up_after_four_red_weeks(repo):
    (repo / "config/habit_schema.yaml").write_text(yaml.safe_dump({"daily_habits": [
        {"id": "read-15-min", "frequency": 7, "started": ago(27)},
        {"id": "family-dinner", "frequency": 7, "started": ago(90), "scored": False, "item": "item-x"}]}))
    assert ("habit:read-15-min", "trial") in states(repo)
    put(repo, nm.HABITS["daily"], [{"habit_id": "read-15-min", "date": ago(n), "completed": True} for n in range(7)])
    assert states(repo) == [("focus:f-guitar", "change")]  # and the hand-rated one is never judged


def test_a_feature_used_on_under_five_days_gets_a_trial_and_over_it_a_change(repo, monkeypatch):
    feature(monkeypatch, [40, 39, 38])
    assert ("feature:menu", "trial") in states(repo)
    feature(monkeypatch, [45, 44, 43, 42, 40])
    assert ("feature:menu", "change") in states(repo)
    assert next(c["idle"] for c in nm.candidates(repo, TODAY) if c["kind"] == "feature") == 40


def test_a_fresh_repo_brings_up_no_feature(repo, monkeypatch):
    feature(monkeypatch, [])
    put(repo, "data/day-tracking.ndjson", [{"date": ago(5)}])
    assert states(repo) == [("focus:f-guitar", "change")]
    put(repo, "data/day-tracking.ndjson", [])
    done_tasks(repo, "p-guitar", [1])
    assert states(repo) == []


def test_dropping_needs_two_failed_changes_or_a_year(repo):
    tried(repo, "did-not-work")
    assert states(repo) == [("focus:f-guitar", "change")]
    tried(repo, "did-not-work", "did-not-work")
    assert states(repo) == [("focus:f-guitar", "drop")]
    tried(repo, "never-started", "never-started")
    assert states(repo) == [("focus:f-guitar", "change")]


def test_tried_dropped_and_snoozed_items_stay_away(repo):
    for status in ("trying", "dropped"):
        tried(repo, status)
        assert states(repo) == []
    tried(repo)
    nm._save_state(repo, {"snoozed": {"focus:f-guitar": ago(-1)}})
    assert states(repo) == []


# ---------------------------------------------------------------- the form
def test_the_form_is_one_item_and_the_sessions(repo):
    assert shown(repo) == ["focus:f-guitar", nm.SESSIONS]


def test_a_check_that_is_due_takes_the_weeks_turn(repo):
    tried(repo, "trying", item="habit:x")
    assert shown(repo)[0] == "ww-20250401-001"


def test_the_end_of_a_turn_asks_to_swap(repo):
    rows = get(repo, nm.FOCUS)
    rows[0]["turn_ends"] = ago(1)
    put(repo, nm.FOCUS, rows)
    assert shown(repo) == ["focus:f-guitar", nm.TURN, nm.SESSIONS]


def test_a_low_sleep_week_holds_the_offer_back_but_never_twice_running(repo):
    put(repo, nm.HABITS["daily"], [{"habit_id": "sleep-on-time", "date": ago(n), "completed": True} for n in range(8, 35)])
    put(repo, "data/review-ledger.ndjson", [{"id": "not-moving"}])
    assert nm.held(repo, TODAY) and shown(repo) == [nm.SESSIONS]
    put(repo, "data/review-ledger.ndjson", [{"id": "not-moving", "held": True}])
    assert shown(repo) == ["focus:f-guitar", nm.SESSIONS]


# ---------------------------------------------------------------- saving
def save(repo, rid, choice, note=None):
    return nm.apply(repo, {"choices": {rid: choice}, "notes": {rid: note} if note else {}}, TODAY)


def test_try_it_logs_a_change_checked_in_four_weeks_and_a_note_replaces_it(repo):
    assert save(repo, "focus:f-guitar", "Try it", "one chord a day") == ["Guitar: trying it, checked Jul 8"]
    (row,) = get(repo, nm.WHAT_WORKS)
    assert (row["change"], row["status"], row["review_on"], row["walkthrough"]) == ("one chord a day", "trying", "2025-07-08", None)
    assert save(repo, "focus:f-guitar", "Try it") == ["Guitar: already saved today"]


def test_a_trial_is_checked_in_two_weeks_and_waits_for_its_first_use(repo):
    done_tasks(repo, "p-guitar", [50])
    save(repo, "focus:f-guitar", "Try it")
    assert nm.pending_walkthrough(repo)["review_on"] == "2025-06-24"


def test_not_now_waits_four_weeks_and_drop_is_left_to_the_agent(repo):
    assert save(repo, "focus:f-guitar", "Not now") == ["Guitar: not now, back in 4 weeks"]
    assert states(repo) == [] and nm._state(repo)["snoozed"] == {"focus:f-guitar": "2025-07-08"}
    assert save(repo, "focus:f-guitar", "Drop it")[0].startswith("DROP focus:f-guitar")
    assert get(repo, nm.WHAT_WORKS)[0]["status"] == "dropped"


@pytest.mark.parametrize("choice,status", nm.CHECK_STATUS.items())
def test_a_check_is_saved(repo, choice, status):
    tried(repo, "trying")
    save(repo, "ww-20250401-001", choice)
    assert get(repo, nm.WHAT_WORKS)[0]["status"] == status


def test_after_two_failures_try_it_needs_a_note(repo):
    tried(repo, "did-not-work", "did-not-work")
    assert save(repo, "focus:f-guitar", "Try it")[0].startswith("SKIPPED")
    assert save(repo, "focus:f-guitar", "Try it", "ukulele")[0].startswith("Guitar: trying")


def test_sessions_count_for_the_one_that_was_on_before_a_swap(repo):
    out = nm.apply(repo, {"choices": {nm.TURN: "Swap", nm.SESSIONS: "3+"}}, TODAY)
    assert out[0] == "Guitar: 3+ sessions" and out[1].startswith("Drawing has the slot until")
    assert get(repo, nm.CHECKINS) == [{"date": TODAY, "focus_id": "f-guitar", "count": 3}]
    assert [p["status"] for p in get(repo, nm.PROJECTS)] == ["parked", "active"]


def test_answers_that_fit_nothing_say_so(repo):
    put(repo, nm.FOCUS, [])
    out = nm.apply(repo, {"choices": {nm.SESSIONS: "1", nm.TURN: "Swap", "focus:gone": "Try it", "zorp": "Keep"}}, TODAY)
    assert len(out) == 4 and all(line.startswith("SKIPPED") for line in out)


def test_the_agents_words_replace_the_sentence_until_the_form_is_answered(repo):
    nm.set_words(repo, "focus:f-guitar", "play the  first verse\nafter lunch", TODAY)
    assert "Try this: play the first verse after lunch." in nm.pick(repo, TODAY)["detail"]
    with pytest.raises(SystemExit):
        nm.set_words(repo, "focus:other", "x", TODAY)
    save(repo, nm.SESSIONS, "0")
    assert "words" not in nm._state(repo)
