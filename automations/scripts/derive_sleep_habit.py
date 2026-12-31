#!/usr/bin/env python3
"""Derive the `sleep-on-time` habit log from wearable sleep data.

The watch already knows whether you were asleep on time, so the evening
check-in should not have to ask. The bar is NOT redefined here:
`qqrt.timing` in day-tracking.ndjson is already "asleep at or before the
target time" (qqrt.py, `timing_asleep_by_min` in its config). This script only
mirrors that field into the habit log so the Current Focus light, the habit
rates and the Trello card all read the same number. A self-reported habit log
has holes, and a hole is indistinguishable from a miss at compute time.

Idempotent: re-running rewrites the derived rows in place and never touches a
row from another source. A night the watch sent nothing for gets a `No data` skip
row (`skip_reason: "no wearable data"`), so it comes off the days that count instead
of reading as a miss. Those rows run from the habit's `started`, or the first night the
watch ever timed if that is later, to yesterday: today is still in progress, and a repo
with no watch gets none.

Usage: python3 automations/scripts/derive_sleep_habit.py [--dry-run]
"""
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

import habit_kinds

REPO_ROOT = Path(__file__).resolve().parents[2]
DAY_TRACKING = REPO_ROOT / "data" / "day-tracking.ndjson"
HABITS_DAILY = REPO_ROOT / "7-habits" / "_data" / "habits-daily.ndjson"
HABIT_SCHEMA = REPO_ROOT / "config" / "habit_schema.yaml"

HABIT_ID = "sleep-on-time"
SOURCE = "fitbit-derived"


def derived_rows(day_records, started=None, today=None):
    """One row per night: done or not when the timing is known, else `No data`.

    `No data` rows are written only when `today` is given, from max(started, the first
    timed night) to the day before `today`."""
    rows = {}
    for rec in day_records:
        timing = (rec.get("qqrt") or {}).get("timing")
        if timing is None or not rec.get("date"):
            continue
        rows[rec["date"]] = {"habit_id": HABIT_ID, "date": rec["date"],
                             "completed": bool(timing), "source": SOURCE}
    if rows and today:
        day = date.fromisoformat(max(min(rows), started or ""))
        while day.isoformat() < today:
            rows.setdefault(day.isoformat(), {
                "habit_id": HABIT_ID, "date": day.isoformat(), "completed": False, "skipped": True,
                "skip_reason": habit_kinds.NO_DATA, "source": SOURCE})
            day += timedelta(days=1)
    return [rows[d] for d in sorted(rows)]


def merge(existing, rows):
    """Replace this habit's derived rows, leave every other row untouched.

    Keyed on (habit_id, date) so a re-run after a health re-fetch corrects a
    night rather than appending a second, contradictory row for it.
    """
    by_date = {r["date"]: r for r in rows}
    out, seen = [], set()
    for row in existing:
        if row.get("habit_id") != HABIT_ID:
            out.append(row)
            continue
        if row.get("source") != SOURCE:
            # A hand-logged row for this habit is a deliberate override; keep it
            # and drop the derived one for that date rather than fighting over it.
            out.append(row)
            seen.add(row.get("date"))
            continue
        replacement = by_date.get(row.get("date"))
        if replacement is not None and row.get("date") not in seen:
            out.append(replacement)
            seen.add(row["date"])
        # a derived row whose night lost its data falls out entirely
    out.extend(r for d, r in sorted(by_date.items()) if d not in seen)
    return out


def _read_ndjson(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def _write_ndjson(path, records):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(r) + "\n" for r in records))
    tmp.replace(path)


def declared_habit(schema_path=None, habit_id=HABIT_ID):
    """The schema's entry for the habit this script writes, or None.

    A repo that renamed or removed the habit gets no derived rows, so the
    validator never sees an undeclared habit_id. Rename HABIT_ID above to
    point the script at your own sleep-timing habit.
    """
    schema_path = schema_path or HABIT_SCHEMA
    if not schema_path.exists():
        return None
    schema = yaml.safe_load(schema_path.read_text()) or {}
    return next((h for h in schema.get("daily_habits") or [] if h.get("id") == habit_id), None)


def main(argv):
    habit = declared_habit()
    if habit is None:
        print(f"{HABIT_ID}: not declared in config/habit_schema.yaml; nothing to derive.")
        return 0
    days = _read_ndjson(DAY_TRACKING)
    today = datetime.now(ZoneInfo(os.environ.get("LOCAL_TZ") or "America/Denver")).date().isoformat()
    # A habit you log by hand (no `auto_derived`) keeps the watch's verdicts but gets no
    # `No data` rows: your own log is the feed there.
    rows = derived_rows(days, habit_kinds.started(habit), today if habit.get("auto_derived") else None)
    existing = _read_ndjson(HABITS_DAILY)
    merged = merge(existing, rows)

    added = len(merged) - len(existing)
    on_target = sum(1 for r in rows if r["completed"])
    no_data = sum(1 for r in rows if r.get("skipped"))
    timed = len(rows) - no_data
    print(f"{HABIT_ID}: {timed} nights with known timing, "
          f"{on_target} on target ({round(100 * on_target / timed) if timed else 0}%), {no_data} No data")
    if "--dry-run" in argv:
        print(f"(dry run — would write {len(merged)} rows, {added:+d} vs current)")
        return 0
    if merged == existing:
        print("no change.")
        return 0
    _write_ndjson(HABITS_DAILY, merged)
    print(f"wrote {len(merged)} rows ({added:+d}).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
