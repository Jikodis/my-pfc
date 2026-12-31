#!/usr/bin/env python3
"""Derive the Current Focus traffic light from its vehicles.

The light is NOT hand-typed. Each focus declares vehicle habits, and may declare
vehicle projects, in 4-focus/_data/focus.ndjson. The light is the AVERAGE of every
vehicle's share, so one habit cannot decide it alone:
  - a measured habit: its completion rate. The first is reported as `primary` for the
    surfaces that show one count, the rest as `supporting`.
  - a hand-rated habit (`scored: false`, habit_kinds.py): SET_RATE of the light you set,
    your newest answer for the habit's area item. Listed under `hand`. No answer yet:
    left out.
  - a project: SET_RATE of its light (project_gauges.project_light). No light yet: left
    out.
Nothing to average means `unknown`, never red. A focus with no vehicle at all (a
Currently Consuming one may have none) keeps the light stored in focus.ndjson.

Rate math follows 7-habits/AGENTS.md rule 2:
  - unlogged days inside the window count as MISSES
  - days logged {skipped: true}, a wearable's `No data` days included, drop out of BOTH
    numerator and denominator

Thresholds: green >= 0.70 · yellow 0.40-0.69 · red < 0.40

Usage:
    python3 automations/scripts/focus_status.py            # print JSON
    python3 automations/scripts/focus_status.py --write     # also rewrite status
"""

import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import habit_kinds  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
FOCUS_FILE = REPO / "4-focus/_data/focus.ndjson"
DAILY_FILE = REPO / "7-habits/_data/habits-daily.ndjson"
MONTHLY_FILE = REPO / "7-habits/_data/habits-monthly.ndjson"
SCHEMA_FILE = REPO / "config/habit_schema.yaml"
TMP_FILE = REPO / "data/.jq_update.tmp"

SET_RATE = {"green": 1.0, "yellow": 0.5, "red": 0.0}  # a set or project light's share of the average
GREEN_FLOOR = 0.70
YELLOW_FLOOR = 0.40
WINDOW_DAYS = 28

_LETTER = {"high": "A", "medium": "B", "low": "C"}


def code(focus):
    """Two-letter impact/urgency code, impact first. high=A, medium=B, low=C."""
    return _LETTER[focus["impact"]] + _LETTER[focus["urgency"]]


def light(rate):
    """Traffic light for a completion rate in [0, 1]."""
    if rate >= GREEN_FLOOR:
        return "green"
    if rate >= YELLOW_FLOOR:
        return "yellow"
    return "red"


def window_target(frequency, cadence, available_days):
    """How many reps the window asks for, given the habit's LIVE frequency.

    daily:   frequency is per week  -> frequency / 7 * available_days
    monthly: frequency is per month -> frequency / 30 * available_days
    Never returns less than 1 — a zero denominator would make every rate
    undefined and every light red.
    """
    per_day = frequency / 7.0 if cadence == "daily" else frequency / 30.0
    return max(1, round(per_day * available_days))


def _in_window(entry, start, end):
    return start <= entry.get("date", "") <= end


def habit_rate(logs, habit_id, start, end, frequency, cadence):
    """Completion rate for one habit over [start, end] inclusive."""
    mine = [e for e in logs
            if e.get("habit_id") == habit_id and _in_window(e, start, end)]
    completed = sum(1 for e in mine if e.get("completed") is True)
    skipped = sum(1 for e in mine if e.get("skipped") is True)

    span = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    available = max(1, span - skipped)
    target = window_target(frequency, cadence, available)
    return {
        "habit_id": habit_id,
        "completed": completed,
        "target": target,
        "skipped": skipped,
        "rate": min(1.0, completed / target),
    }


def consecutive_red_weeks(logs, habit_id, end, frequency, cadence, max_weeks=8,
                          started=None):
    """How many of the most recent 7-day windows were red, counting back.

    Stops at the first non-red window. Capped at max_weeks so a habit that has
    never been logged returns a bounded number instead of walking to epoch.

    `started` is the habit's start date. Weeks that began before the habit
    existed are NOT counted — otherwise a habit created today immediately reads
    "red 8 weeks running" and trips the forcing function on day one, which is
    the exact opposite of what the ramp is for. Only full weeks the habit was
    alive for count.
    """
    return _weeks_running(logs, habit_id, end, frequency, cadence, max_weeks, started, "red")


def consecutive_green_weeks(logs, habit_id, end, frequency, cadence, max_weeks=8,
                            started=None):
    """The same count for green weeks: what earns a ramp habit its next step."""
    return _weeks_running(logs, habit_id, end, frequency, cadence, max_weeks, started, "green")


def _weeks_running(logs, habit_id, end, frequency, cadence, max_weeks, started, colour):
    end_d = date.fromisoformat(end)
    started_d = date.fromisoformat(started) if started else None
    streak = 0
    for w in range(max_weeks):
        w_end = end_d - timedelta(days=7 * w)
        w_start = w_end - timedelta(days=6)
        if started_d and w_start < started_d:
            break
        r = habit_rate(logs, habit_id, w_start.isoformat(), w_end.isoformat(),
                       frequency, cadence)
        if light(r["rate"]) != colour:
            break
        streak += 1
    return streak


def combined_red_weeks(vehicles, daily_logs, monthly_logs, end, max_weeks=8):
    """consecutive_red_weeks for the average of every measured vehicle's weekly rate.

    `vehicles` is [(habit_id, frequency, cadence, started)]. A week counts only for the
    vehicles alive for all of it; a week no vehicle was alive for stops the count."""
    end_d = date.fromisoformat(end)
    streak = 0
    for w in range(max_weeks):
        w_end = end_d - timedelta(days=7 * w)
        w_start = (w_end - timedelta(days=6)).isoformat()
        rates = [habit_rate(monthly_logs if cadence == "monthly" else daily_logs, hid,
                            w_start, w_end.isoformat(), frequency, cadence)["rate"]
                 for hid, frequency, cadence, started in vehicles if not started or w_start >= started]
        if not rates or light(sum(rates) / len(rates)) != "red":
            break
        streak += 1
    return streak


def _habit_index(schema):
    """{habit_id: (frequency, cadence, started)} for every measured habit."""
    idx = {}
    for block, cadence in (("daily_habits", "daily"), ("monthly_habits", "monthly")):
        for h in schema.get(block) or []:
            if habit_kinds.kind(h) == "measured":
                idx[h["id"]] = (h["frequency"], cadence, habit_kinds.started(h))
    return idx


def hand_lights_from(schema, checkins):
    """{habit_id: light or None} for every hand-rated habit: the newest answer for its item."""
    from area_items import ANSWER_LIGHT, latest_answers
    answers = latest_answers(checkins)
    return {h["id"]: ANSWER_LIGHT.get((answers.get(h.get("item")) or {}).get("answer"))
            for h in habit_kinds.hand_habits(schema)}


def compute(focuses, daily_logs, monthly_logs, schema, end_date,
            window_days=WINDOW_DAYS, project_lights=None, hand_lights=None):
    """Per-focus status. Retired focuses are excluded entirely.

    `project_lights` is {project_id: (light, why)} (project_gauges.project_lights) and
    `hand_lights` {habit_id: light or None} (hand_lights_from)."""
    project_lights = project_lights or {}
    hand_lights = hand_lights or {}
    idx = _habit_index(schema)
    hand_ids = {h["id"] for h in habit_kinds.hand_habits(schema)}
    start = (date.fromisoformat(end_date) - timedelta(days=window_days - 1)).isoformat()
    out = []

    for f in focuses:
        if f.get("retired_date"):
            continue
        named = f.get("habits") or []
        # A habit that has not begun yet (a class that starts next week) gives no light.
        vehicles = [(hid, *idx[hid]) for hid in named
                    if hid in idx and not (idx[hid][2] and idx[hid][2] > end_date)]
        rates = []
        for hid, frequency, cadence, started in vehicles:
            logs = monthly_logs if cadence == "monthly" else daily_logs
            # A habit's window starts no earlier than the habit itself — days
            # before it existed are not misses.
            h_start = max(start, started) if started else start
            r = habit_rate(logs, hid, h_start, end_date, frequency, cadence)
            r["cadence"] = cadence
            r["light"] = light(r["rate"])
            rates.append(r)
        hand = [{"habit_id": hid, "light": hand_lights.get(hid)} for hid in named if hid in hand_ids]
        projects = []
        for pid in f.get("projects") or []:
            plight, why = project_lights.get(pid, (None, "project not found"))
            projects.append({"project_id": pid, "light": plight, "why": why})

        shares = [r["rate"] for r in rates] + [SET_RATE[v["light"]] for v in hand + projects if v["light"]]
        rate = sum(shares) / len(shares) if shares else None

        weeks_red = 0
        if f.get("parked"):
            status = "parked"
        elif not named and not projects and f.get("status") in SET_RATE:
            status = f["status"]  # no vehicle: the light set by hand
        elif rate is None:
            status = "unknown"
        else:
            status = light(rate)
            weeks_red = combined_red_weeks(vehicles, daily_logs, monthly_logs, end_date)

        out.append({
            "focus_id": f["id"],
            "title": f.get("title", ""),
            "tier": f.get("tier", ""),
            "code": code(f),
            "impact": f["impact"],
            "urgency": f["urgency"],
            "parked": bool(f.get("parked")),
            "status": status,
            "rate": rate,
            "primary": rates[0] if rates else None,
            "supporting": rates[1:],
            "hand": hand,
            "projects": projects,
            "weeks_red": weeks_red,
        })
    return out


def _read_ndjson(path):
    if not Path(path).exists():
        return []
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def _write_status(results):
    """Rewrite `status` in focus.ndjson via jq. Parked/unknown keep their
    stored status — only a real derived light is written back."""
    mapping = {r["focus_id"]: r["status"] for r in results
               if r["status"] in ("green", "yellow", "red")}
    if not mapping:
        return
    # NOTE: "--argjson", "m", <value> must be three separate argv elements.
    # Collapsing them into one "--argjson m" string makes jq fail and leaves an
    # empty focus.ndjson behind.
    with TMP_FILE.open("w") as out:
        subprocess.run(
            ["jq", "-c", "--argjson", "m", json.dumps(mapping),
             "if $m[.id] then .status = $m[.id] else . end", str(FOCUS_FILE)],
            stdout=out, check=True)
    TMP_FILE.replace(FOCUS_FILE)


def local_today():
    """Today in LOCAL_TZ; a server usually runs on UTC."""
    return datetime.now(ZoneInfo(os.environ.get("LOCAL_TZ") or "America/Denver")).date().isoformat()


def status_rows(repo=REPO, today=None):
    """Per-focus status rows computed from the files under `repo`."""
    from project_gauges import project_lights
    today = today or local_today()
    focuses = _read_ndjson(repo / "4-focus/_data/focus.ndjson")
    ids = {pid for f in focuses if not f.get("retired_date") for pid in f.get("projects") or []}
    lights = {}
    if ids:
        tasks = (_read_ndjson(repo / "6-tasks/_data/tasks.ndjson")
                 + _read_ndjson(repo / "6-tasks/_data/tasks-archive.ndjson"))
        lights = project_lights(ids, _read_ndjson(repo / "5-projects/_data/projects.ndjson"), tasks,
                                _read_ndjson(repo / "6-tasks/_data/task_events.ndjson"), date.fromisoformat(today))
    schema = yaml.safe_load((repo / "config/habit_schema.yaml").read_text())
    return compute(
        focuses,
        _read_ndjson(repo / "7-habits/_data/habits-daily.ndjson"),
        _read_ndjson(repo / "7-habits/_data/habits-monthly.ndjson"),
        schema,
        today,
        project_lights=lights,
        hand_lights=hand_lights_from(schema, _read_ndjson(repo / "2-areas/_data/area-checkins.ndjson")),
    )


def main():
    results = status_rows()
    if "--write" in sys.argv:
        _write_status(results)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
