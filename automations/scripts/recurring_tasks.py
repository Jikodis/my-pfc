#!/usr/bin/env python3
"""Recurring tasks: each rule in 6-tasks/_data/recurring.ndjson makes an ordinary task
shortly before every due date.

    python3 automations/scripts/recurring_tasks.py [--dry-run] [--today YYYY-MM-DD]

Use a habit for something you want to do often (it gets a rate). Use a recurring task
for one job that must be finished once each time it comes round, such as a monthly bill.
Because each occurrence is a normal task, every surface shows it with no extra code.

Rule shape: config/recurring_task_schema.yaml. How it behaves:
  - The task appears `lead_days` (default 2) before its due date.
  - Monthly rules keep the start's day of the month, or the month's last day if shorter.
  - Nothing is made for dates before the rule's `created`, so an old start is safe.
  - An occurrence is made once. A live or archived task with the same `recurring_id`
    and `occurrence` counts as made, whatever its status.
  - A missed occurrence stays open and the next one still arrives on time.

The daily sync (scripts/daily-sync.sh, step 5) runs it each morning.
"""

import calendar
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import ndjson_file  # noqa: E402

REPO_ROOT = SCRIPT_DIR.parents[1]
DATA = Path("6-tasks/_data")
DEFAULT_LEAD_DAYS = 2
SOURCE = "automation"


def _nth_date(rule, n):
    """The rule's n-th due date, counting from 0."""
    start, steps = date.fromisoformat(rule["start"]), n * int(rule["every"])
    if rule["unit"] != "month":
        return start + timedelta(days=steps * (7 if rule["unit"] == "week" else 1))
    years, month0 = divmod(start.month - 1 + steps, 12)
    year, month = start.year + years, month0 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def occurrences(rule, until):
    """Due dates up to `until` (ISO), leaving out any before the rule was created."""
    first = rule.get("created") or rule["start"]
    dates, n = [], 0
    while (due := _nth_date(rule, n).isoformat()) <= until:
        if due >= first:
            dates.append(due)
        n += 1
    return dates


def due_to_spawn(rule, today, made):
    """Due dates whose task should exist by `today` but does not."""
    if rule.get("active") is False:
        return []
    lead = timedelta(days=int(rule.get("lead_days", DEFAULT_LEAD_DAYS)))
    until = (date.fromisoformat(today) + lead).isoformat()
    return [d for d in occurrences(rule, until) if d not in made]


def next_id(records, today):
    """The next free task-YYYYMMDD-NNN for today."""
    prefix = f"task-{today.replace('-', '')}-"
    suffixes = [str(r.get("id", ""))[len(prefix):] for r in records
                if str(r.get("id", "")).startswith(prefix)]
    highest = max((int(s) for s in suffixes if s.isdigit()), default=0)
    return f"{prefix}{highest + 1:03d}"


def make_task(rule, occurrence, task_id, today):
    """An ordinary open task, linked back to its rule."""
    template = rule["task"]
    return {
        "id": task_id,
        "status": "open",
        "description": template["description"],
        "notes": template.get("notes"),
        "size": template["size"],
        "location": template["location"],
        "impact": template["impact"],
        "urgency": template["urgency"],
        "agent_doable": template.get("agent_doable"),
        "project": template.get("project", "none"),
        "area": template.get("area"),
        "depends_on": None,
        "deadline": occurrence,
        "created": today,
        "completed": None,
        "source": SOURCE,
        "recurring_id": rule["id"],
        "occurrence": occurrence,
        "source_email_thread_id": None,
        "source_email_subject": None,
    }


def _read(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run(repo, today, dry_run=False):
    """Make every missing task; returns one line per task."""
    data = Path(repo) / DATA
    known = _read(data / "tasks.ndjson") + _read(data / "tasks-archive.ndjson")
    lines = []
    for rule in _read(data / "recurring.ndjson"):
        made = {t.get("occurrence") for t in known if t.get("recurring_id") == rule["id"]}
        for due in due_to_spawn(rule, today, made):
            task = make_task(rule, due, next_id(known, today), today)
            known.append(task)
            lines.append(f"{task['description']} (due {due})")
            if not dry_run:
                ndjson_file.append(data / "tasks.ndjson", task)
                ndjson_file.append(data / "task_events.ndjson", {
                    "task_id": task["id"], "event": "created", "timestamp": today, "source": SOURCE})
    return lines


def main(argv):
    if "--today" in argv:
        today = argv[argv.index("--today") + 1]
    else:
        today = datetime.now(ZoneInfo(os.environ.get("LOCAL_TZ", "America/Denver"))).date().isoformat()
    dry_run = "--dry-run" in argv
    lines = run(REPO_ROOT, today, dry_run)
    for line in lines:
        print(f"{'would add' if dry_run else 'added'}: {line}")
    print(f"recurring tasks: {len(lines)} {'to add' if dry_run else 'added'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
