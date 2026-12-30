"""task_rank: due tasks and important tasks take turns."""
import json
import subprocess
import sys

import task_rank as r

TODAY = "2025-01-15"


def task(tid, impact="medium", urgency="medium", deadline=None, **extra):
    return {"id": tid, "impact": impact, "urgency": urgency, "deadline": deadline,
            "created": "2025-01-01", **extra}


def order(*tasks):
    return [t["id"] for t in r.rank(tasks, TODAY)]


def test_code_uses_the_stored_priority_then_impact_and_urgency():
    assert r.code(task("a", priority="AB")) == "AB"
    assert r.code(task("a", "high", "low")) == "AC"


def test_due_means_overdue_or_within_two_days():
    due = {d: r.is_due(task("a", deadline=d), TODAY)
           for d in ("2025-01-02", "2025-01-15", "2025-01-17", "2025-01-18")}
    assert due == {"2025-01-02": True, "2025-01-15": True, "2025-01-17": True, "2025-01-18": False}
    assert not r.is_due(task("a"), TODAY)


def test_queues_alternate_and_never_repeat_a_task():
    assert order(task("top", "high", "high"), task("late", "low", "low", "2025-01-10"),
                 task("soon", "low", "medium", "2025-01-16"), task("plain")) == ["late", "top", "soon", "plain"]


def test_an_important_due_task_does_not_wait_behind_older_overdue_ones():
    assert order(task("old1", "low", "low", "2025-01-01"), task("old2", "low", "low", "2025-01-02"),
                 task("urgent", "high", "high", "2025-01-16")) == ["old1", "urgent", "old2"]


def test_with_nothing_due_it_is_priority_order():
    assert order(task("c", "low", "low"), task("a", "high", "high"), task("b")) == ["a", "b", "c"]
    assert order() == []


def test_command_line_prints_ranked_tasks_with_reasons():
    stdin = "\n".join(json.dumps(t) for t in (task("b"), task("a", deadline="2025-01-10")))
    out = subprocess.run([sys.executable, r.__file__, "--today", TODAY], input=stdin,
                         capture_output=True, text=True, check=True).stdout
    rows = [json.loads(line) for line in out.splitlines()]
    assert [(x["id"], x["rank_why"]) for x in rows] == [
        ("a", "overdue since 2025-01-10"), ("b", "priority BB")]
