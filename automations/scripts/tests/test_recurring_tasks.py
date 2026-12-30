"""recurring_tasks: a rule makes one ordinary task per due date."""
import json

import pytest

import recurring_tasks as r

RULE = {"id": "rec-water-plants", "active": True, "every": 2, "unit": "week",
        "start": "2025-01-06", "lead_days": 2, "created": "2025-01-01",
        "task": {"description": "Water the plants", "size": "S", "location": "Home",
                 "impact": "low", "urgency": "medium", "area": "household"}}


def rule(**changes):
    return {**RULE, **changes}


def test_every_other_week():
    assert r.occurrences(RULE, "2025-02-05") == ["2025-01-06", "2025-01-20", "2025-02-03"]
    assert r.occurrences(RULE, "2025-01-05") == []


def test_monthly_uses_the_last_day_of_short_months_and_crosses_the_year():
    monthly = rule(every=1, unit="month", start="2024-12-31", created="2024-12-01")
    assert r.occurrences(monthly, "2025-03-31") == ["2024-12-31", "2025-01-31", "2025-02-28", "2025-03-31"]


def test_every_third_day():
    assert r.occurrences(rule(every=3, unit="day"), "2025-01-12") == ["2025-01-06", "2025-01-09", "2025-01-12"]


def test_an_old_start_does_not_make_past_tasks():
    assert r.occurrences(rule(start="2024-01-01", created="2025-01-10"), "2025-01-20") == ["2025-01-13"]


def test_a_task_appears_lead_days_early_and_only_once():
    assert r.due_to_spawn(RULE, "2025-01-03", set()) == []
    assert r.due_to_spawn(RULE, "2025-01-04", set()) == ["2025-01-06"]
    assert r.due_to_spawn(RULE, "2025-01-04", {"2025-01-06"}) == []


def test_a_missed_one_does_not_block_the_next_and_a_stopped_rule_makes_none():
    assert r.due_to_spawn(RULE, "2025-01-18", {"2025-01-06"}) == ["2025-01-20"]
    assert r.due_to_spawn(rule(active=False), "2025-01-18", set()) == []


def test_next_id_follows_the_highest_used_today():
    used = [{"id": "task-20250104-001"}, {"id": "task-20250104-004"}, {"id": "task-20250103-009"}]
    assert r.next_id(used, "2025-01-04") == "task-20250104-005"
    assert r.next_id([], "2025-01-04") == "task-20250104-001"


@pytest.fixture
def repo(tmp_path):
    data = tmp_path / "6-tasks/_data"
    data.mkdir(parents=True)
    (data / "recurring.ndjson").write_text(json.dumps(RULE) + "\n")
    (data / "tasks.ndjson").write_text(json.dumps({"id": "task-20250104-001"}) + "\n")
    return tmp_path


def rows(repo, name):
    path = repo / "6-tasks/_data" / name
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_run_adds_the_task_and_its_event_once(repo):
    assert r.run(repo, "2025-01-04") == ["Water the plants (due 2025-01-06)"]
    made = rows(repo, "tasks.ndjson")[1]
    assert made["id"] == "task-20250104-002" and made["status"] == "open"
    assert (made["deadline"], made["occurrence"], made["recurring_id"]) == ("2025-01-06", "2025-01-06", RULE["id"])
    assert made["project"] == "none" and made["area"] == "household" and made["source"] == "automation"
    assert [e["task_id"] for e in rows(repo, "task_events.ndjson")] == [made["id"]]
    assert r.run(repo, "2025-01-05") == []
    assert len(rows(repo, "tasks.ndjson")) == 2


def test_an_archived_task_counts_as_made(repo):
    (repo / "6-tasks/_data/tasks-archive.ndjson").write_text(
        json.dumps({"id": "x", "recurring_id": RULE["id"], "occurrence": "2025-01-06"}) + "\n")
    assert r.run(repo, "2025-01-04") == []


def test_dry_run_and_a_missing_rules_file_write_nothing(repo, tmp_path):
    assert len(r.run(repo, "2025-01-04", dry_run=True)) == 1
    assert len(rows(repo, "tasks.ndjson")) == 1 and rows(repo, "task_events.ndjson") == []
    assert r.run(tmp_path / "empty", "2025-01-04") == []
