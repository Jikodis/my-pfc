#!/usr/bin/env python3
"""
The record changes every writer shares: complete a task, log a habit, park a focus,
choose from the day's task menu.

The Trello sync (`trello_writeback.py`) and the web UI's writer (`web_write.py`)
both call these, so a task completed from the Trello board and one completed from
the browser leave the same rows behind. Each function changes the lists it is handed,
in place, and reads no file and no clock: the caller loads the records, passes the
local date, and writes the result back. Checks that depend on config (a habit's
cadence, `auto_derived`) are the caller's.

The rules mirror the skills: `pfc-complete-task`, `pfc-pick-tasks` and `pfc-focus`
PARK / UNPARK.
"""

from __future__ import annotations


# The lists of a daily-focus record that hold task ids: today's shape, then the older one.
ID_LISTS = ("menu", "back", "chosen", "skipped", "critical")


def _find(records: list[dict], record_id: str) -> dict | None:
    return next((r for r in records if r.get("id") == record_id), None)


def named_ids(record: dict) -> set[str]:
    """Every task id a daily-focus record names."""
    ids = {t for key in ID_LISTS for t in record.get(key) or []}
    return ids | {record[key] for key in ("bonus", "project") if record.get(key)}


def complete_task(tasks: list[dict], events: list[dict], task_id: str, today: str,
                  source: str) -> tuple[str, dict]:
    """Mark a task done and log the event, dated `today`. The daily menu record is not
    touched: a chosen task counts as done when the task itself is.

    Returns ('completed' | 'already_done' | 'unknown', info) where info is
    {"title", "email_linked"}. `email_linked` tells the caller the source email can be
    archived (`pfc-complete-task`). Only 'completed' changes anything.
    """
    task = _find(tasks, task_id)
    if task is None:
        return "unknown", {"title": "", "email_linked": False}

    thread = task.get("source_email_thread_id")
    info = {
        "title": task.get("description") or "",
        "email_linked": isinstance(thread, str) and thread != "",
    }
    if task.get("status") == "done":
        return "already_done", info

    task["status"] = "done"
    task["completed"] = today
    events.append({"task_id": task_id, "event": "completed", "timestamp": today, "source": source})
    return "completed", info


DROP_NOTE = "Dropped: won't do."


def drop_task(tasks: list[dict], events: list[dict], task_id: str, today: str,
              source: str, focus: list[dict] | None = None) -> tuple[str, dict]:
    """Drop an open task the user decided not to do: log a `deleted` event, the way a drop
    made in chat is logged.

    The record itself is removed by the caller, at `info["index"]`, through its file
    layer (`NdjsonFile.remove_at`), because the line has to go with it. When the
    task is named anywhere in `focus` (on a menu, chosen, skipped, or in an older record's
    picks), `info["archive"]` is a copy stamped `dropped: today` for the caller to append
    to the task archive, because every id in a daily record must still name a task
    (`scripts/validate.sh`) and the history keeps its title. Returns ('dropped' | 'not_open' | 'unknown', info) where info is
    {"title", "email_linked", "index", "archive"}. Only 'dropped' changes anything.
    """
    index = next((i for i, r in enumerate(tasks) if r.get("id") == task_id), None)
    if index is None:
        return "unknown", {"title": "", "email_linked": False, "index": None, "archive": None}
    task = tasks[index]
    thread = task.get("source_email_thread_id")
    info = {
        "title": task.get("description") or "",
        "email_linked": isinstance(thread, str) and thread != "",
        "index": index,
        "archive": None,
    }
    if task.get("status") != "open":
        return "not_open", info
    if any(task_id in named_ids(day) for day in focus or []):
        info["archive"] = {**task, "dropped": today}
    events.append({"task_id": task_id, "event": "deleted", "timestamp": today, "source": source,
                   "note": DROP_NOTE})
    return "dropped", info


# How many days back a page may still log a habit. Past a week nobody can say from
# memory whether the habit happened, so an older day goes through chat, where the
# day's own records can be read first.
LOG_WINDOW_DAYS = 7


def log_habit(logs: list[dict], habit_id: str, today: str, source: str) -> str:
    """Mark the habit done on the date `today`, keeping one row per habit and date.

    A completed row is left alone ('already_logged'). A row that says missed or
    skipped, which a chat log can write, is updated in place: completed,
    re-sourced, and stripped of its skip fields ('updated'). A second row for the
    same date would count the habit twice and fail `scripts/validate.sh`. With no
    row for the date, one is appended ('logged').
    """
    for row in logs:
        if row.get("habit_id") == habit_id and row.get("date") == today:
            if row.get("completed") is True:
                return "already_logged"
            row["completed"] = True
            row["source"] = source
            row.pop("skipped", None)
            row.pop("skip_reason", None)
            return "updated"
    logs.append({"habit_id": habit_id, "date": today, "completed": True, "source": source})
    return "logged"


def move_to_work(tasks: list[dict], events: list[dict], task_ids: list[str], today: str,
                 source: str) -> tuple[str, dict]:
    """Take work tasks out of this system once they are copied into the one the job uses.

    Checks every id before changing anything. Returns ('moved' | 'unknown' | 'not_open' |
    'not_work', {"titles", "indexes", "archive"}). The caller removes the records at
    `indexes` and appends `archive`: copies stamped `moved_to_work`, still open, so a task
    that was only moved never counts as done.
    """
    ids = list(dict.fromkeys(task_ids))
    where = {t.get("id"): i for i, t in enumerate(tasks)}
    info: dict = {"titles": [], "indexes": [], "archive": []}
    for task_id in ids:
        task = tasks[where[task_id]] if task_id in where else None
        if task is None:
            return "unknown", info
        if task.get("status") != "open":
            return "not_open", info
        if task.get("work") is not True:
            return "not_work", info
    for task_id in ids:
        task = tasks[where[task_id]]
        info["titles"].append(task.get("description") or "")
        info["indexes"].append(where[task_id])
        info["archive"].append({**task, "moved_to_work": today})
        events.append({"task_id": task_id, "event": "moved_to_work", "timestamp": today, "source": source})
    return "moved", info


def set_parked(focus: list[dict], focus_id: str, parked: bool, today: str | None = None) -> tuple[str, dict]:
    """Park or unpark a focus. A record with no `parked` field counts as not parked.

    Returns ('updated' | 'unchanged' | 'unknown', {"title"}). A retired focus
    (`retired_date` set) is 'unknown': it is off every list and cannot be parked.
    """
    record = _find(focus, focus_id)
    if record is None or record.get("retired_date"):
        return "unknown", {"title": ""}
    info = {"title": record.get("title") or ""}
    if bool(record.get("parked", False)) == parked:
        return "unchanged", info
    record["parked"] = parked
    if not parked and record.get("rests_until"):
        record["rests_until"] = None  # back on by hand: no longer waiting for its turn
    if not parked and record.get("slot") and today:
        record["slot_since"] = today  # the "not moving" count starts again
    return "updated", info


def rate_day(days: list[dict], day: str, energy: int, mood: int, focus: int,
             hyperfocused: bool | None) -> str:
    """Rate a day: the home page's rating card (`rate-day` in `web_write.py`).

    `rating` is round((energy + mood + focus) / 3), never asked (`pfc-log-day`).
    `hyperfocused` is optional: written when given, otherwise left as it is, or null on
    a new row. Fields never asked for here (exercised, sick, notes) stay as they are,
    or null on a new row. A day that already has a rating is left alone
    ('already_rated'). A row without one (the health fetch writes those) is filled in
    place ('updated'); with no row, a new one is appended ('added').
    """
    rating = int((energy + mood + focus) / 3 + 0.5)
    row = next((r for r in days if r.get("date") == day), None)
    if row is not None and row.get("rating") is not None:
        return "already_rated"
    asked = {"rating": rating, "energy": energy, "focus": focus, "mood": mood}
    if hyperfocused is not None:
        asked["hyperfocused"] = hyperfocused
    if row is not None:
        row.update(asked)
        return "updated"
    days.append({"date": day, "rating": rating, "energy": energy, "focus": focus, "mood": mood,
                 "exercised": None, "sick": None, "hyperfocused": hyperfocused, "notes": None})
    return "added"


def _day_record(focus: list[dict], day: str) -> dict | None:
    return next((r for r in focus if r.get("date") == day), None)


def store_menu(focus: list[dict], day: str, menu: dict) -> str:
    """Save the rows offered on `day` (`{"menu": [...], "back": [...]}`), so they stay the
    same all day. The first save wins. A record written before the menu existed gains the
    menu fields and keeps its own. Returns 'added' | 'updated' | 'unchanged'."""
    record = _day_record(focus, day)
    status = "updated"
    if record is None:
        record = {"date": day}
        focus.append(record)
        status = "added"
    elif "menu" in record:
        return "unchanged"
    record.update({"menu": list(menu["menu"]), "back": list(menu["back"]), "chosen": [],
                   "skipped": list(record.get("skipped") or [])})
    return status


def choose_task(focus: list[dict], day: str, task_id: str, menu: dict) -> str:
    """"I'll do this": the task joins the day's `chosen` list and leaves `skipped`. `menu`
    is saved first when the day has none. Returns 'chosen' | 'unchanged'."""
    store_menu(focus, day, menu)
    record = _day_record(focus, day)
    if task_id in (record.get("chosen") or []):
        return "unchanged"
    record["chosen"] = [*(record.get("chosen") or []), task_id]
    record["skipped"] = [t for t in record.get("skipped") or [] if t != task_id]
    return "chosen"


def unchoose_task(focus: list[dict], day: str, task_id: str) -> str:
    """Undo a choice. The task goes back to the menu. Returns 'unchosen' | 'unchanged'."""
    record = _day_record(focus, day)
    if record is None or task_id not in (record.get("chosen") or []):
        return "unchanged"
    record["chosen"] = [t for t in record["chosen"] if t != task_id]
    return "unchosen"


def stamp_review(ledger: list[dict], review_id: str, day: str) -> str:
    """Set a rolling review's `last_done` to `day`. 'stamped' | 'unchanged' | 'unknown'.

    A sample review (`mode` missing or `sample`) keeps `seen`, so a Skip still brings new
    rows next time; any other review starts its next round from the top. What an agent run
    left (`flag`, `failed_on`) is answered by the stamp."""
    row = _find(ledger, review_id)
    if row is None:
        return "unknown"
    clears = ["flag", "failed_on"] + ([] if (row.get("mode") or "sample") == "sample" else ["seen"])
    if row.get("last_done") == day and not any(row.get(k) for k in clears):
        return "unchanged"
    row["last_done"] = day
    for k in clears:
        row.pop(k, None)
    return "stamped"


def mark_review_seen(ledger: list[dict], review_id: str, rows: list[str]) -> str:
    """Set the rows a review has asked this round (`seen`) to exactly `rows`; none starts
    the round over. 'saved' | 'unchanged' | 'unknown'."""
    row = _find(ledger, review_id)
    if row is None:
        return "unknown"
    rows = list(dict.fromkeys(rows))
    if (row.get("seen") or []) == rows:
        return "unchanged"
    if rows:
        row["seen"] = rows
    else:
        row.pop("seen", None)
    return "saved"


def flag_review(ledger: list[dict], review_id: str, text: str) -> str:
    """The one sentence an agent-run review leaves for the user; every surface shows it
    until a stamp clears it. 'saved' | 'unchanged' | 'unknown'."""
    row = _find(ledger, review_id)
    if row is None:
        return "unknown"
    if row.get("flag") == text:
        return "unchanged"
    row["flag"] = text
    return "saved"


FAIL_DAYS_TO_FLAG = 3


def review_failed(ledger: list[dict], review_id: str, day: str) -> str:
    """An agent-run review could not run: `day` joins `failed_on` and it is not stamped,
    so the next run tries again. The third such day leaves a flag, unless one is up.
    'saved' | 'flagged' | 'unchanged' | 'unknown'."""
    row = _find(ledger, review_id)
    if row is None:
        return "unknown"
    days = row.get("failed_on") or []
    if day in days:
        return "unchanged"
    row["failed_on"] = [*days, day]
    if len(row["failed_on"]) < FAIL_DAYS_TO_FLAG or row.get("flag"):
        return "saved"
    row["flag"] = f"{row.get('label') or review_id} could not run on its own for {FAIL_DAYS_TO_FLAG} days. Run it in chat?"
    return "flagged"


def review_missed(ledger: list[dict], review_id: str, day: str) -> str:
    """A big review's window (first day `day`) closed with this part unanswered. Only
    pfc-usage-audit reads it. 'saved' | 'unchanged' | 'unknown'."""
    row = _find(ledger, review_id)
    if row is None:
        return "unknown"
    if day in (row.get("missed") or []):
        return "unchanged"
    row["missed"] = [*(row.get("missed") or []), day]
    return "saved"


def skip_suggestion(focus: list[dict], day: str, task_id: str, menu: dict) -> str:
    """"Not today": every surface hides the task for that day, and it is no longer chosen.
    The saved menu rows never change. `menu` is saved first when the day has none.
    Returns 'added' (the day had no record) | 'updated' | 'unchanged'."""
    stored = store_menu(focus, day, menu)
    record = _day_record(focus, day)
    skipped, chosen = record.get("skipped") or [], record.get("chosen") or []
    if task_id in skipped and task_id not in chosen:
        return stored
    record["skipped"] = [*(t for t in skipped if t != task_id), task_id]
    record["chosen"] = [t for t in chosen if t != task_id]
    return "added" if stored == "added" else "updated"


def set_rating(snapshots: list[dict], key: str, light: str, note: str | None, day: str,
               logged_at: str) -> str:
    """Change one area's (or room's) light in the life-wheel or household-status history.

    The newest snapshot is copied to a new one dated `day` with that key's light changed;
    every other rating and note is kept. `note` None leaves the key's note alone, an empty
    string clears it, any other text sets it. A second change on the same day edits that
    day's snapshot instead of adding a tie for newest. Returns 'added' | 'updated' |
    'unchanged' | 'unknown' (the key is not in the newest snapshot).
    """
    if not snapshots:
        return "unknown"
    latest = max(enumerate(snapshots), key=lambda p: (p[1].get("date") or "", p[0]))[1]
    if key not in (latest.get("ratings") or {}):
        return "unknown"
    ratings = {**latest["ratings"], key: light}
    notes = dict(latest.get("notes") or {})
    if note is not None:
        if note:
            notes[key] = note
        else:
            notes.pop(key, None)
    if ratings == latest["ratings"] and notes == (latest.get("notes") or {}):
        return "unchanged"
    if latest.get("date") == day:
        latest.update({"ratings": ratings, "notes": notes, "logged_at": logged_at})
        return "updated"
    snapshots.append({"date": day, "ratings": ratings, "notes": notes, "logged_at": logged_at})
    return "added"


def retire_anchor(grounding: list[dict], anchor_id: str, today: str) -> str:
    """Retire a front-of-mind anchor (`data/grounding.ndjson`). 'retired' | 'unchanged' (already retired) | 'unknown'."""
    row = _find(grounding, anchor_id)
    if row is None:
        return "unknown"
    if row.get("status") == "retired":
        return "unchanged"
    row["status"] = "retired"
    row["retired_date"] = today
    return "retired"


ACTIVE_PROJECTS_MAX = 4  # the same limit scripts/validate.sh checks


def set_project(projects: list[dict], project_id: str, active: bool) -> str:
    """Switch a project between active and parked. 'updated' | 'unchanged' | 'unknown' |
    'closed' (a done or dropped project is not switched). Parking clears `critical`,
    which only an active project may carry."""
    row = _find(projects, project_id)
    if row is None:
        return "unknown"
    if row.get("status") in ("done", "dropped"):
        return "closed"
    status = "active" if active else "parked"
    if row.get("active") is active and row.get("status") == status:
        return "unchanged"
    row["active"] = active
    row["status"] = status
    if not active:
        row.pop("critical", None)
    return "updated"
