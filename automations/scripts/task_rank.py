#!/usr/bin/env python3
"""One ranking for open tasks, shared by every surface that offers them.

    python3 automations/scripts/task_rank.py [--today YYYY-MM-DD] < candidates.ndjson

Reads candidate tasks (open, not deferred, not blocked) as NDJSON and prints them
best first, one per line, each with a `rank_why` field.

Deadlines and importance both matter, and neither may crowd out the other, so two
queues take turns:

  due queue       overdue, or due within DUE_WINDOW_DAYS: soonest deadline, then
                  priority code, then oldest
  priority queue  every task: priority code (AA first, CC last), then deadline,
                  then oldest

The due queue goes first. A task in both queues is listed once, and when one queue
runs out the other supplies the rest. The priority code is the task's `priority`
when it has one, else its impact and urgency as letters (high A, medium B, low C).
"""

import json
import os
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DUE_WINDOW_DAYS = 2
LETTERS = {"high": "A", "medium": "B", "low": "C"}
NO_DEADLINE = "9999-12-31"


def _letter(word):
    """high | medium | low as A | B | C. A record that already holds a letter keeps it."""
    word = (word or "").lower()
    return word.upper() if word in ("a", "b", "c") else LETTERS.get(word, "C")


def code(task):
    """Two letters, importance then urgency; a stored `priority` wins."""
    return task.get("priority") or _letter(task.get("impact")) + _letter(task.get("urgency"))


def is_due(task, today):
    """Overdue, or due within the window that starts today."""
    if not task.get("deadline"):
        return False
    last_day = date.fromisoformat(today) + timedelta(days=DUE_WINDOW_DAYS)
    return task["deadline"] <= last_day.isoformat()


def rank(tasks, today):
    """Every task once, alternating the due queue and the priority queue."""
    tasks = list(tasks)

    def age(t):
        return t.get("created") or ""

    due = iter(sorted((t for t in tasks if is_due(t, today)),
                      key=lambda t: (t["deadline"], code(t), age(t))))
    important = iter(sorted(tasks, key=lambda t: (code(t), t.get("deadline") or NO_DEADLINE, age(t))))
    current, other = due, important
    ranked, seen = [], set()
    while len(ranked) < len(tasks):
        # The next task of this queue that the other one has not already supplied.
        task = next((t for t in current if t["id"] not in seen), None)
        if task is not None:
            ranked.append(task)
            seen.add(task["id"])
        current, other = other, current
    return ranked


def why(task, today):
    """One plain reason for the task's place."""
    if not is_due(task, today):
        return f"priority {code(task)}"
    verb = "overdue since" if task["deadline"] < today else "due"
    return f"{verb} {task['deadline']}"


def main(argv):
    if "--today" in argv:
        today = argv[argv.index("--today") + 1]
    else:
        today = datetime.now(ZoneInfo(os.environ.get("LOCAL_TZ", "America/Denver"))).date().isoformat()
    tasks = [json.loads(line) for line in sys.stdin if line.strip()]
    for task in rank(tasks, today):
        print(json.dumps({**task, "rank_why": why(task, today)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
