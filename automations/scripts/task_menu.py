"""The rules of the daily task menu: what is offered, what rests, what carries over.

The menu is a short list to choose from, not an assignment. It holds up to five ranked
rows (`task_rank.py`, with at least one quick task when there is one) and up to three
"back" rows: the tasks not seen for longest, so nothing in the list is forgotten.

A row shown three days running rests for four, because a list that never changes stops
being read. Tasks due soon do not rest. A task chosen yesterday and not finished stays
in view for one more day.

Nothing here reads a file or a clock: callers pass the daily-focus records, the ranked
candidates and the date. Records may use the menu shape (menu/back/chosen/skipped) or
the older picks shape (critical/bonus); both count as having been shown.
"""

from datetime import date, timedelta

import task_rank

MENU_RANKED = 5
MENU_BACK = 3
DAYS_ON = 3
DAYS_OFF = 4
QUICK_SIZES = ("XS", "S")
STALE_OVERDUE_DAYS = 7


def _shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def record_for(records, day):
    """The day's record, or None. The last one wins if a day was written twice."""
    return next((r for r in reversed(records) if r.get("date") == day), None)


def stored_menu(records, day):
    """The rows saved for `day`, or None when no menu was saved."""
    record = record_for(records, day)
    if not record or "menu" not in record:
        return None
    return {key: list(record.get(key) or []) for key in ("menu", "back")}


def shown_dates(records):
    """Task id -> the set of dates it was offered on."""
    shown = {}
    for record in records:
        offered = [*(record.get("menu") or []), *(record.get("back") or []),
                   *(record.get("critical") or [])]
        if record.get("bonus"):
            offered.append(record["bonus"])
        for task_id in offered:
            shown.setdefault(task_id, set()).add(record["date"])
    return shown


def always_shown(task, day):
    """Due soon or just overdue: never rests, never swapped out. A task overdue for
    longer than STALE_OVERDUE_DAYS has a date that stopped meaning much, so it takes
    its turn like the others."""
    return task_rank.is_due(task, day) and task["deadline"] >= _shift(day, -STALE_OVERDUE_DAYS)


def is_resting(task_id, shown, day):
    """True for DAYS_OFF days after a run of DAYS_ON days in view."""
    dates = shown.get(task_id, ())
    for ended in range(1, DAYS_OFF + 1):
        if all(_shift(day, -ended - n) in dates for n in range(DAYS_ON)):
            return True
    return False


def last_shown(task_id, shown, day):
    return max((d for d in shown.get(task_id, ()) if d < day), default=None)


def carried(records, day):
    """Yesterday's chosen tasks that today has neither chosen again nor skipped."""
    yesterday = record_for(records, _shift(day, -1)) or {}
    today = record_for(records, day) or {}
    settled = {*(today.get("chosen") or []), *(today.get("skipped") or [])}
    return [t for t in yesterday.get("chosen") or [] if t not in settled]


def build_menu(candidates, records, day):
    """The rows for `day` from `candidates`, which arrive ranked."""
    yesterday = record_for(records, _shift(day, -1)) or {}
    already_on_it = set(yesterday.get("chosen") or [])
    candidates = [t for t in candidates if t["id"] not in already_on_it]
    shown = shown_dates(records)

    awake = [t for t in candidates if always_shown(t, day) or not is_resting(t["id"], shown, day)]
    ranked, waiting = awake[:MENU_RANKED], awake[MENU_RANKED:]
    if not any(t.get("size") in QUICK_SIZES for t in ranked):
        quick = next((t for t in waiting if t.get("size") in QUICK_SIZES), None)
        movable = [i for i, t in enumerate(ranked) if not always_shown(t, day)]
        if quick and movable:
            ranked[movable[-1]] = quick

    def longest_unseen(task):
        seen = last_shown(task["id"], shown, day)
        return (seen or "", task.get("created") or "")  # never seen sorts first

    in_ranked = {t["id"] for t in ranked}
    back = sorted((t for t in candidates if t["id"] not in in_ranked), key=longest_unseen)
    return {"menu": [t["id"] for t in ranked], "back": [t["id"] for t in back[:MENU_BACK]]}


def view(menu, records, day, open_ids, eligible_ids):
    """What a surface draws: tasks being worked on, then the rows still on offer."""
    menu = menu or {"menu": [], "back": []}
    today = record_for(records, day) or {}
    chosen = list(today.get("chosen") or [])
    carry = [t for t in carried(records, day) if t not in chosen]
    hidden = {*chosen, *carry, *(today.get("skipped") or [])}
    shown = shown_dates(records)

    def offered(key):
        return [t for t in menu[key] if t not in hidden and t in eligible_ids]

    return {
        "on_it": [{"id": t, "from_yesterday": t in carry} for t in chosen + carry if t in open_ids],
        "ranked": offered("menu"),
        "back": [{"id": t, "last_shown": last_shown(t, shown, day)} for t in offered("back")],
    }


def back_label(last, day):
    """The grey line on a back row."""
    if last is None:
        return "never shown before"
    seen = date.fromisoformat(last)
    year = "" if last[:4] == day[:4] else f", {seen.year}"
    return f"last shown {seen:%b} {seen.day}{year}"


def menu_done_days(records, completed, days):
    """(days with a menu task finished that day, days that had a menu). `completed` is a
    set of (task id, date) pairs."""
    with_menu = [r for r in records if "menu" in r and r.get("date") in days]
    done = sum(
        any((t, r["date"]) in completed
            for key in ("menu", "back", "chosen") for t in r.get(key) or [])
        for r in with_menu)
    return done, len(with_menu)
