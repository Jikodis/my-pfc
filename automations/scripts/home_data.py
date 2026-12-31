#!/usr/bin/env python3
"""Data for the one-page web UI home (web/src/lib/computed.ts).

    python3 automations/scripts/web_data.py --home [--today YYYY-MM-DD]

Every rule behind a number on the home page lives here or in the script it calls
(focus_status.py for traffic lights), never in TypeScript. `build_home` returns one
dict, and `web/src/lib/computed.ts` types it.
"""

import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import qqrt  # noqa: E402
import task_menu  # noqa: E402
import task_rank  # noqa: E402
import focus_slots  # noqa: E402
from focus_status import status_rows  # noqa: E402

REPO = SCRIPT_DIR.parents[1]

EVENING_HOUR = 18  # from this hour on, "rate your day" means today, not yesterday
BROKEN_AWAKE_MINUTES = 60  # this much awake time in the night breaks it
BROKEN_EFFICIENCY_PCT = 85  # sleep efficiency below this also breaks a night
ROTATION_EPOCH = date(2025, 1, 1)
FOCUS_ORDER = {"red": 0, "yellow": 1, "green": 2}
SYNC_STALE_HOURS = 30  # the daily sync runs once a morning; a day and a few hours late is a miss
DEFAULT_SYNC_LOG = "/tmp/pfc-daily-sync.log"
SYNC_DONE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) DONE ok=(\d+) fail=(\d+)\s*$")

MAX_NEEDS_YOU = 2
DEADLINE_WINDOW_DAYS = 2
EMAIL_PRIORITIES = ("AA", "AB", "BA")
HANDOFF_COUNT = 3

def _ndjson(rel):
    p = REPO / rel
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def rotate(items, day):
    """Stable daily pick: index = days since ROTATION_EPOCH mod len. None when empty."""
    if not items:
        return None
    days = (date.fromisoformat(day) - ROTATION_EPOCH).days
    return items[days % len(items)]


def rate_target_date(now):
    """The day the rating prompt is about: today from EVENING_HOUR on, else yesterday."""
    d = now.date() if now.hour >= EVENING_HOUR else now.date() - timedelta(days=1)
    return d.isoformat()


def _values_list():
    path = REPO / "1-values/values.md"
    if not path.exists():
        return []
    return [m.group(1).strip() for m in re.finditer(r"^[ \t]*\d+\.[ \t]+(\S.*)$", path.read_text(), re.M)]


def _frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    return meta


def _vision_value(text, values):
    """First value named in bold under '## Why it matters' (visions carry no values field)."""
    m = re.search(r"^## Why it matters\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not m:
        return None
    known = {v.lower(): v for v in values}
    for name in re.findall(r"\*\*([^*]+)\*\*", m.group(1)):
        if name.strip().lower() in known:
            return known[name.strip().lower()]
    return None


def _visions(values):
    """Active visions, sorted by slug. Skips the template, README and AGENTS files."""
    out = []
    for p in sorted((REPO / "3-visions").glob("*.md")):
        if p.name in ("_template.md", "README.md", "AGENTS.md"):
            continue
        text = p.read_text()
        meta = _frontmatter(text)
        if meta.get("status") != "active":
            continue
        title = re.search(r"^# (.+)$", text, re.M)
        out.append({
            "id": p.stem,
            "title": title.group(1).strip() if title else p.stem,
            "area": meta.get("area"),
            "value": _vision_value(text, values),
        })
    return out


def _body(today):
    """Last night's sleep and whether it was a broken night."""
    row = next((r for r in _ndjson("data/day-tracking.ndjson") if r.get("date") == today), {})
    health = row.get("health") or {}
    sleep, awake = health.get("sleep_hours"), health.get("awake_minutes")
    eff = qqrt.efficiency(sleep, awake)
    broken = bool(
        (awake is not None and awake >= BROKEN_AWAKE_MINUTES)
        or (eff is not None and eff < BROKEN_EFFICIENCY_PCT)
    )
    return {"sleep_hours": sleep, "awake_minutes": awake, "broken_night": broken, "window": TREND_DAYS}


def _welcome_back(today):
    """True when the last rating AND the last day a task was chosen are both older than yesterday."""
    yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    rated = [r["date"] for r in _ndjson("data/day-tracking.ndjson") if r.get("rating") is not None]
    # A menu nobody chose from is not a sign of use; `critical` is the older records' shape.
    picked = [r["date"] for r in _ndjson("6-tasks/_data/daily-focus.ndjson")
              if r.get("chosen") or (r.get("critical") and r.get("source") != "auto")]
    return max(rated, default="") < yesterday and max(picked, default="") < yesterday


def _is_blocked(task, open_ids):
    return any(d in open_ids for d in task.get("depends_on") or [])


def _area_title(area):
    """Display name from 2-areas/<area>/statement.md's heading, else the id title-cased."""
    path = REPO / "2-areas" / area / "statement.md"
    if path.exists():
        m = re.search(r"^# (.+)$", path.read_text(), re.M)
        if m:
            return re.split(r"\s+[\u2014-]\s+", m.group(1).strip())[0].strip()
    return area.replace("-", " ").title()


def _area_fallback(task):
    return [_area_title(task["area"])] if task.get("area") else []


def _why_chain(task, projects, focus_rows, visions):
    """[focus title, vision title, value] by following links the records carry:
    task.project -> project.vision -> vision, and the focus whose link is that vision.
    Stops at the first missing link; never invents one (web/AGENTS.md rule 2)."""
    project = projects.get(task.get("project"))
    vision = next((v for v in visions if project and v["id"] == project.get("vision")), None)
    if not vision:
        return _area_fallback(task)
    focus = next((f for f in focus_rows
                  if (f.get("link") or {}).get("type") == "vision" and f["link"].get("ref") == vision["id"]), None)
    chain = [focus["title"]] if focus else []
    chain.append(vision["title"])
    if vision.get("value"):
        chain.append(vision["value"])
    return chain


def _row(task, ctx):
    return {"id": task["id"], "title": task["description"], "why": _why_chain(task, *ctx)}


def _needs_you(open_tasks, focus, today):
    """Deadlines in the window (deferred tasks left out), then high-priority email tasks,
    then red focuses. _tag_menu caps the list. A deadline row carries its ISO `date` for
    the page to format; other rows carry `date: None`."""
    limit = (date.fromisoformat(today) + timedelta(days=DEADLINE_WINDOW_DAYS)).isoformat()
    due = sorted((t for t in open_tasks
                  if not t.get("deferred") and t.get("deadline") and t["deadline"] <= limit),
                 key=lambda t: t["deadline"])
    out = [{"kind": "deadline", "id": t["id"], "title": t["description"],
            "why": "overdue since" if t["deadline"] < today else "due", "date": t["deadline"]} for t in due]
    seen = {t["id"] for t in due}
    out += [{"kind": "email", "id": t["id"], "title": t["description"], "why": f"priority {t['priority']} email",
             "date": None}
            for t in open_tasks
            if t.get("source_email_thread_id") and t.get("priority") in EMAIL_PRIORITIES and t["id"] not in seen]
    out += [{"kind": "focus", "id": f["focus_id"], "title": f["title"],
             "why": f"red for {f['weeks_red']} weeks" if f.get("weeks_red") else "red", "date": None}
            for f in focus if f["status"] == "red"]
    return out


def _tag_menu(home):
    """A task due soon can be on today's menu and in needs_you. Tag each needs_you row
    with `on_menu`, and give each menu row a `flag`: the {why, date} of its needs_you row
    when that has a date, else None. Surfaces leave tagged rows out of What needs you and
    show the flag on the menu row, so one task has one Done. Only untagged rows count
    toward MAX_NEEDS_YOU."""
    rows = [*home["menu"]["on_it"], *home["menu"]["ranked"], *home["menu"]["back"]]
    ids = {r["id"] for r in rows}
    kept, room, dated = [], MAX_NEEDS_YOU, {}
    for n in home["needs_you"]:
        n["on_menu"] = n["kind"] != "focus" and n["id"] in ids
        if n["on_menu"]:
            if n.get("date"):
                dated[n["id"]] = {"why": n["why"], "date": n["date"]}
        elif room:
            room -= 1
        else:
            continue
        kept.append(n)
    home["needs_you"] = kept
    for r in rows:
        r["flag"] = dated.get(r["id"])


def project_home(task, projects):
    """The project a task is listed under, or None when it belongs on the task list.

    One rule for every surface. A long course can add ninety tasks to a project and bury
    the errands, so a task in an open project (active or parked) is listed under that
    project and kept off the task list and the menu; the project's next task reaches the
    day through the Next project steps card. A task in no project, or in one that is
    finished or missing, stays on the task list so it is never lost. `projects` maps id
    to row."""
    project = projects.get(task.get("project"))
    return project if project and project.get("status") not in ("done", "dropped") else None


def is_work_task(task, projects):
    """An open task for the day job (`work: true`) that no open project lists. These are
    only on the web Work tab, to be copied into the system the job uses."""
    return task.get("status") == "open" and task.get("work") is True and not project_home(task, projects)


def project_steps(active):
    """The Next project steps card: the next task of each active project, in the Projects
    band's order. A project with no task ready is left out."""
    return [{**p["next_task"], "project_id": p["id"], "project": p["name"], "critical": p["critical"]}
            for p in active if p.get("next_task")]


def menu_candidates(day, tasks=None):
    """The tasks the menu for `day` can offer, best first (task_rank.rank): open, not
    deferred, not blocked, not one an agent can finish, not a work task, and in no open
    project (project_home). Which of them rest is task_menu.build_menu's rule, not this one's. `tasks` are the records a writer has open;
    without them the task file is read."""
    if tasks is None:
        tasks = _ndjson("6-tasks/_data/tasks.ndjson")
    open_tasks = [t for t in tasks if t.get("status") == "open"]
    open_ids = {t["id"] for t in open_tasks}
    projects = {p["id"]: p for p in _ndjson("5-projects/_data/projects.ndjson")}
    return task_rank.rank([t for t in open_tasks if not t.get("deferred") and not _is_blocked(t, open_ids)
                           and t.get("agent_doable") != "yes" and t.get("work") is not True
                           and not project_home(t, projects)], day)


def _saved_or_built(day, records, candidates):
    saved = task_menu.stored_menu(records, day)
    return (saved, True) if saved is not None else (task_menu.build_menu(candidates, records, day), False)


def day_menu(day, records, tasks=None):
    """({menu, back}, stored) for `day`: the saved rows, or freshly built ones. Readers and
    writers both call this, so saving a menu never changes what it shows."""
    return _saved_or_built(day, records, menu_candidates(day, tasks))


def _home_menu(day, records, open_by_id, ctx):
    """The menu for `day` as page rows. A row whose task closed or stopped being eligible
    is left out."""
    candidates = menu_candidates(day)
    menu, stored = _saved_or_built(day, records, candidates)
    seen = task_menu.view(menu, records, day, set(open_by_id), {t["id"] for t in candidates})

    def row(task_id, **more):
        return {**_row(open_by_id[task_id], ctx), "flag": None, **more}

    return {
        "date": day,
        "stored": stored,
        "on_it": [row(r["id"], from_yesterday=r["from_yesterday"]) for r in seen["on_it"]],
        "ranked": [row(t, quick=open_by_id[t].get("size") in task_menu.QUICK_SIZES) for t in seen["ranked"]],
        "back": [row(r["id"], label=task_menu.back_label(r["last_shown"], day)) for r in seen["back"]],
    }


def _live(focus_row):
    """A foundation or pursuit that is not parked: the focuses the page offers as today's."""
    return focus_row.get("tier") in ("foundation", "pursuit") and not focus_row.get("parked")


def _linked_vision(focus_record, visions):
    link = (focus_record or {}).get("link") or {}
    if link.get("type") != "vision":
        return None
    return next((v for v in visions if v["id"] == link.get("ref")), None)


def _focus_projects(focus_id, focus_record, projects, visions):
    """Active projects that name this focus (project.focus) or the vision it links to
    (project.vision), id and name. Only links the records carry; none is invented."""
    vision = _linked_vision(focus_record, visions)
    return [{"id": p["id"], "name": p.get("name") or p["id"]} for p in projects.values()
            if p.get("status") == "active"
            and (p.get("focus") == focus_id or (vision and p.get("vision") == vision["id"]))]


def _focus_of_day(focus, focus_links, visions, today):
    """One live focus per day, rotating in id order, with its linked vision and that vision's value."""
    live = sorted((f for f in focus if _live(f)), key=lambda f: f["focus_id"])
    f = rotate(live, today)
    if not f:
        return None
    vision = _linked_vision(focus_links.get(f["focus_id"]), visions)
    return {"id": f["focus_id"], "title": f["title"],
            "vision": vision["title"] if vision else None, "value": vision.get("value") if vision else None}


HABIT_KEYS = ("id", "title", "description", "auto_derived", "cadence", "state_today",
              "logged_today", "logged_yesterday")
STALE_AREA_DAYS = 31
REPICK_RED_WEEKS = 4  # 28 days
PROJECT_CLOSED = ("done", "dropped", "parked")


def answer_age(set_on, today):
    """How old an answer is, in words: `set today`, `set 5 days ago`, `set 6 weeks ago`."""
    days = (date.fromisoformat(today) - date.fromisoformat(set_on)).days
    if days <= 0:
        return "set today"
    if days == 1:
        return "set yesterday"
    if days < 14:
        return f"set {days} days ago"
    if days < 61:
        return f"set {days // 7} weeks ago"
    return f"set {days // 30} months ago"


def hand_habit_of_day(today, checkins, schema):
    """The one hand-rated habit shown today (rotate), with the light you set for it:
    {id, title, light, set_on, age}, or None when no habit is hand-rated.

    The light is only ever your newest answer for the habit's area item. No answer means
    no light, and an old answer keeps its colour and shows its age."""
    import area_items
    import habit_kinds

    h = rotate(habit_kinds.hand_habits(schema), today)
    if not h:
        return None
    answer = area_items.latest_answers(checkins).get(h.get("item")) or {}
    light = area_items.ANSWER_LIGHT.get(answer.get("answer"))
    set_on = answer.get("date") if light else None
    return {"id": h["id"], "title": h.get("short") or h.get("description") or h["id"],
            "light": light, "set_on": set_on, "age": answer_age(set_on, today) if set_on else None}


def _hand_habit(today):
    import yaml
    schema = yaml.safe_load((REPO / "config/habit_schema.yaml").read_text()) or {}
    return hand_habit_of_day(today, _ndjson("2-areas/_data/area-checkins.ndjson"), schema)


def _habits(today):
    """Every active measured daily and monthly habit, in habit_rows order. A hand-rated
    habit has no row here; its one line is `hand_habit`."""
    import yaml
    from web_data import habit_rows

    schema = yaml.safe_load((REPO / "config/habit_schema.yaml").read_text()) or {}
    rows = habit_rows(schema, _ndjson("7-habits/_data/habits-daily.ndjson"),
                      _ndjson("7-habits/_data/habits-monthly.ndjson"), today)
    # title_plain: the page's name, acronyms spelled out (HABIT_PLAIN); `title` stays
    # as it is for the TRMNL and Trello surfaces that read it.
    return [{**{k: r[k] for k in HABIT_KEYS}, "title_plain": _plain_title(r["title"])} for r in rows]


# Acronyms in habit titles that the web page spells out, e.g. {"HIIT": "Interval training"}.
HABIT_PLAIN = {}


def _plain_title(title):
    return " ".join(HABIT_PLAIN.get(w, w) for w in title.split(" "))


def _questions():
    """The numbered lines under '## Current Questions' in 0-me/questions.md."""
    path = REPO / "0-me/questions.md"
    if not path.exists():
        return []
    m = re.search(r"^## Current Questions\n(.*?)(?=^## |\Z)", path.read_text(), re.S | re.M)
    if not m:
        return []
    return [{"n": int(n), "text": t.strip()}
            for n, t in re.findall(r"^(\d+)\.\s+(.+)$", m.group(1), re.M)]


def _label(key):
    return key.replace("_", " ").capitalize()


def _lights(rel, today):
    """The latest row of a ratings file as {date, stale, rows}, red first, then yellow, then green."""
    rows = _ndjson(rel)
    if not rows:
        return {"date": None, "stale": True, "rows": []}
    # Newest date, then the later line: the same row pfc_writes.set_rating copies and edits.
    latest = max(enumerate(rows), key=lambda p: (p[1].get("date") or "", p[0]))[1]
    age = (date.fromisoformat(today) - date.fromisoformat(latest["date"])).days
    notes = latest.get("notes") or {}
    out = [{"key": k, "label": _label(k), "light": v, "note": notes.get(k) or None}
           for k, v in (latest.get("ratings") or {}).items()]
    out.sort(key=lambda r: FOCUS_ORDER.get(r["light"], 3))
    return {"date": latest["date"], "stale": age > STALE_AREA_DAYS, "rows": out}


def _areas(today):
    """The life wheel's areas with their items (area_items.py): each row's light is the
    rollup of its items' lights, or its manual life-wheel light when no item has data.
    The band's date is the newer of the wheel snapshot and the newest check-in, and it
    is stale past STALE_AREA_DAYS like the wheel was. Returns (areas, plate)."""
    import area_items
    wheel = _lights("2-areas/_data/life-wheel.ndjson", today)
    res = area_items.build(REPO, today, wheel)
    newest = max((d for d in (wheel["date"], res["checked"]) if d), default=None)
    stale = newest is None or (date.fromisoformat(today) - date.fromisoformat(newest)).days > STALE_AREA_DAYS
    for row in res["rows"]:
        row["why"] = _area_why(row)
    return {"date": newest, "stale": stale, "rows": res["rows"]}, res["plate"]


def household_parked():
    """True while the household rooms are parked (`household_parked: true` in
    config/automation_config.yaml, for a stretch when nobody tracks the rooms)."""
    try:
        import yaml
        cfg = yaml.safe_load((REPO / "config/automation_config.yaml").read_text()) or {}
    except Exception:  # noqa: BLE001 — a missing or broken config shows the rooms
        return False
    return bool(cfg.get("household_parked"))


def _area_why(row):
    """Why an area is the colour it is, in one line, for every surface (web, Trello,
    TRMNL). An area lit by its items: the items at least as bad as the
    area, worst and heaviest first, each with its own why. A manual light: its note."""
    if row.get("source") != "items":
        return row.get("note") or "set by hand"
    if row.get("light") == "green":
        return "every item on track"
    rank = {"red": 0, "yellow": 1, "green": 2}
    worst = rank.get(row.get("light"), 2)
    drivers = sorted((i for i in row.get("items") or [] if rank.get(i.get("light"), 3) <= worst),
                     key=lambda i: (rank[i["light"]], -(i.get("weight") or 0)))
    return "; ".join(f"{i['title']}: {i['why']}" for i in drivers[:2]) or "from its items"


def _focuses(focus):
    tiers = {"foundation": [], "pursuit": [], "consuming": []}
    for f in focus:
        if f.get("tier") in tiers:
            tiers[f["tier"]].append({**f, "light": f["status"]})
    return tiers


def _repick_nudge(focus):
    """Every limited slot is full and a live pursuit has been red for four weeks or more."""
    live = [f for f in focus if f.get("tier") == "pursuit" and not f.get("parked")]
    if not focus_slots.all_full(live):
        return False
    return any(f["status"] == "red" and f["weeks_red"] >= REPICK_RED_WEEKS for f in live)


def _active_projects(projects):
    return [p for p in projects if p.get("active") is True and p.get("status") not in PROJECT_CLOSED]


def _critical_first(projects):
    """Critical projects first (`critical: true`, at most two, scripts/validate.sh), else registry order."""
    return sorted(projects, key=lambda p: p.get("critical") is not True)


def _projects(projects, ready, tasks=(), events=(), today=None):
    """Active projects (flag set, not done, dropped or parked), critical first, and the parked
    ones (`other`). Any open project that is not active counts as parked.

    Active rows also carry the project gauges from project_gauges.py (the one home of
    both rules): `pace` (parts a week, one decimal), `est_finish`, `days_late` and the
    on-time `light` (None without a deadline), and `days_idle` with `stalled` at
    STALLED_PROJECT_DAYS. The web band shows percent and next task."""
    import project_gauges

    def row(p):
        total = p.get("total_parts") or 0
        task = next((t for t in ready if t.get("project") == p["id"]), None)
        return {"id": p["id"], "name": p.get("name") or p["id"], "area": p.get("area"),
                "status": "active" if p.get("active") is True and p.get("status") not in PROJECT_CLOSED else "parked",
                "critical": p.get("critical") is True,
                "pct": round(100 * (p.get("completed_parts") or 0) / total) if total else 0,
                "next_task": {"id": task["id"], "title": task["description"]} if task else None}

    def gauged(p):
        out = row(p)
        if today is None:
            return out
        day = date.fromisoformat(today)
        v = project_gauges.velocity(p, day)
        idle = project_gauges.days_idle(p, tasks, events, day)
        stalled = idle is not None and idle >= STALLED_PROJECT_DAYS
        out.update({"pace": round(v["parts_per_week"], 1) if v["parts_per_week"] is not None else None,
                    "est_finish": v["estimated_completion"], "days_late": v["days_late"], "light": v["light"],
                    "days_idle": idle, "stalled": stalled,
                    # Stalled for CHRONIC_DAYS more: idle 28 days or more. A critical one never folds away.
                    "chronic": not out["critical"] and stalled and idle >= STALLED_PROJECT_DAYS + CHRONIC_DAYS})
        return out

    active = _critical_first(_active_projects(projects))
    rest = [p for p in projects if p not in active and p.get("status") not in ("done", "dropped")]
    rows = [gauged(p) for p in active]
    if today is not None:
        _mark_chronic(rows, lambda p: p["days_idle"])
    return {"active": rows, "other": [row(p) for p in rest]}


TREND_DAYS = 30
STALLED_PROJECT_DAYS = 14
# A red that has held this long is long-running ("chronic"): the page folds those into
# one count line so a red that is new stands out. Two weeks, the same span as the
# stalled-project rule: a focus red 2+ weeks, a project stalled 14 more days (idle 28+),
# a sleep lever red on at least half of the last 14 nights.
CHRONIC_DAYS = 14


def _mark_chronic(rows, worst):
    """Set `chronic_lead` on the worst chronic row (highest `worst(row)`, first in list
    order on a tie) and False on every other row. Rows already carry `chronic`."""
    lead = None
    for r in rows:
        if r["chronic"] and (lead is None or worst(r) > worst(lead)):
            lead = r
    for r in rows:
        r["chronic_lead"] = r is lead
    return rows
TREND_LIGHT_ORDER = {"red": 0, "yellow": 1, "green": 2}


def _window(today):
    end = date.fromisoformat(today)
    return {(end - timedelta(days=i)).isoformat() for i in range(TREND_DAYS)}


def _pulse(today):
    """Last night's levers, each with its nights on target over the last TREND_DAYS
    (`on` of `n`), so Body first carries both today's reading and the 30-day one."""
    import trmnl_push
    pulse = trmnl_push.build_pfc_pulse({}, today)
    month = {lv["label"]: lv for lv in trmnl_push.build_pfc_pulse_trend({}, today)["levers"]}
    for lv in pulse["levers"]:
        m = month.get(lv["label"])
        lv["on"], lv["n"] = (m["on"], m["n"]) if m else (None, None)
    # Red nights over the last CHRONIC_DAYS tracked nights: a lever red last night and on
    # at least half of them is long-running, not new.
    import pulse as pulse_rules
    hist = pulse_rules.pulse_history(_ndjson("data/day-tracking.ndjson"), CHRONIC_DAYS)
    recent = {s["label"]: s["statuses"] for s in (hist or {}).get("series", {}).values()}
    for lv in pulse["levers"]:
        statuses = recent.get(lv["label"]) or []
        lv["red_nights"] = sum(1 for x in statuses if x == "\U0001F534")
        lv["nights"] = len(statuses)
        lv["chronic"] = lv["mark"] == "RED" and bool(statuses) and lv["red_nights"] * 2 >= len(statuses)
    _mark_chronic(pulse["levers"], lambda lv: lv["red_nights"])
    for lv in pulse["levers"]:
        lv["label_plain"] = LEVER_PLAIN.get(lv["label"], lv["label"])
        lv["target_words"] = target_words(lv["target"])
    return pulse


# Lever names the page spells out (acronyms spelled out). The e-ink and Trello keep
# `label`; the web page shows `label_plain`.
LEVER_PLAIN = {"QQRT score": "Sleep score (quantity, quality, timing)", "REM": "Dream sleep (REM)"}


def _amount(text):
    """One e-ink amount as words: '10m' -> '10 min', '7.4h' -> '7.4 hours', '2x' -> '2 times'."""
    m = re.fullmatch(r"([\d.]+)\s*(m|h|x|pt)?", text.strip())
    if not m:
        return text.strip()
    n, unit = m.group(1), m.group(2)
    one = n == "1"
    return {None: n, "m": f"{n} min", "h": f"{n} hour" if one else f"{n} hours",
            "x": f"{n} time" if one else f"{n} times", "pt": f"{n} point" if one else f"{n} points"}[unit]


def target_words(target):
    """A lever's e-ink target ('<=10m, 70m to yellow', trmnl_push._ascii) as plain words
    for the web page: '10 min or less, 70 min short of yellow'. A clock time reads
    'by 6:45 AM'; a count reads 'or fewer'."""
    m = re.fullmatch(r"(<=|>=)?\s*([^,]*?)(?:,\s*(.+?) to (yellow|green))?", (target or "").strip())
    if not m or not m.group(2):
        return (target or "").strip()
    op, amount, gap, tier = m.groups()
    if re.search(r"\b(AM|PM)$", amount):
        words = f"by {amount}" if op == "<=" else f"{amount} or later" if op == ">=" else amount
    else:
        less = "or fewer" if amount.endswith("x") else "or less"
        words = _amount(amount) + (f" {less}" if op == "<=" else " or more" if op == ">=" else "")
    return f"{words}, {_amount(gap)} short of {tier}" if gap else words


RATING_TRENDS = [("rating", "Day rating"), ("energy", "Energy"), ("mood", "Mood"), ("focus", "Focus")]


def _trends(today):
    """How the last 30 days turned out, red first: the day rating, energy, mood and
    focus averages, and the days something on the task menu got done. Sleep is an input,
    so it lives in Body first (`_pulse`, `_body`), not here."""
    days = _window(today)
    rows = [r for r in _ndjson("data/day-tracking.ndjson") if r.get("date") in days]
    out = []
    for key, name in RATING_TRENDS:
        vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        if vals:
            avg = sum(vals) / len(vals)
            light = "green" if avg >= 4 else "yellow" if avg >= 3 else "red"
            why = f"avg {round(avg, 1)} over {len(vals)} rated days"
        else:
            light, why = "red", "no rated days in 30"
        out.append({"name": name, "light": light, "why": why})

    completed = {(e.get("task_id"), (e.get("timestamp") or "")[:10])
                 for e in _ndjson("6-tasks/_data/task_events.ndjson") if e.get("event") == "completed"}
    done, total = task_menu.menu_done_days(_ndjson("6-tasks/_data/daily-focus.ndjson"), completed, days)
    if total:
        pct = 100 * done / total
        out.append({"name": "Done from the menu", "light": "green" if pct >= 70 else "yellow" if pct >= 40 else "red",
                    "why": f"{done} of {total} menu days"})

    out.sort(key=lambda t: TREND_LIGHT_ORDER[t["light"]])
    return out


def _week(today):
    """The next 7 days from data/calendar-cache.json (week_days)."""
    path = REPO / "data/calendar-cache.json"
    if not path.exists():
        return []
    try:
        events = json.loads(path.read_text()).get("events") or []
    except (OSError, ValueError):
        return []
    return week_days(events, today)


def week_fetched_at():
    """When data/calendar-cache.json was written, as local time without an offset, or None.
    The Week band shows it, so a week that has fallen behind the calendar is visible."""
    try:
        stamp = json.loads((REPO / "data/calendar-cache.json").read_text()).get("fetched_at")
        return datetime.fromisoformat(str(stamp)[:19]).isoformat()
    except (OSError, ValueError, AttributeError):
        return None


def health_changed_at():
    """When the Fitbit data last changed: the time of the newest health-fetch commit, as
    local time without an offset, or None. A fetch that finds nothing new makes no commit."""
    import subprocess
    from zoneinfo import ZoneInfo
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI", "--grep=auto-fetch health", "--",
                              "data/day-tracking.ndjson"], cwd=REPO, capture_output=True, text=True, timeout=10)
        local = datetime.fromisoformat(out.stdout.strip()).astimezone(
            ZoneInfo(os.environ.get("LOCAL_TZ") or "America/Denver"))
        return local.replace(tzinfo=None, microsecond=0).isoformat()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def week_days(events, today):
    """The next 7 days of `events` (Google Calendar event dicts), filtered like the TRMNL
    week screen: [{date, events: [{start, title}]}], all-day events first in a day.
    Multi-day all-day events appear on every day they cover (their end date is exclusive),
    with the `first` and `last` day they cover, so a surface can show one once. An event
    on two calendars comes back twice with one id and is listed once.
    The web Week band reads the cache through _week."""
    import trello_render
    filters = trello_render.load_calendar_filters()
    first = date.fromisoformat(today)
    days = {(first + timedelta(days=i)).isoformat(): [] for i in range(7)}
    seen = set()
    for ev in events:
        if trello_render.calendar_event_excluded(ev, filters) or (ev.get("id") and ev["id"] in seen):
            continue
        seen.add(ev.get("id"))
        start = ev.get("start") or {}
        title = ev.get("summary") or ""
        if start.get("dateTime"):
            if start["dateTime"][:10] in days:
                days[start["dateTime"][:10]].append({"start": start["dateTime"], "title": title})
        elif start.get("date"):
            begin = date.fromisoformat(start["date"][:10])
            stop = ((ev.get("end") or {}).get("date") or "")[:10]
            last = date.fromisoformat(stop) - timedelta(days=1) if stop else begin
            for i in range(max((last - begin).days, 0) + 1):
                d = (begin + timedelta(days=i)).isoformat()
                if d in days:
                    days[d].append({"start": None, "title": title,
                                    "first": begin.isoformat(), "last": last.isoformat()})
    for evs in days.values():
        evs.sort(key=lambda e: (e["start"] is not None, e["start"] or ""))
    return [{"date": d, "events": evs} for d, evs in days.items()]


def _tour_look(areas, focus, active_projects, tasks, today):
    """The one thing the home page asks the user to look at (a row in What needs you): stale life wheel, else a red live focus,
    else an active project idle STALLED_PROJECT_DAYS or more (project_gauges.days_idle)."""
    import project_gauges
    if areas["stale"]:
        return {"kind": "stale_areas", "title": "Life wheel",
                "detail": "last rated" if areas["date"] else "never rated", "date": areas["date"]}
    red = next((f for f in focus if f["status"] == "red" and _live(f)), None)
    if red:
        weeks = red.get("weeks_red")
        return {"kind": "red_focus", "title": red["title"], "detail": f"red for {weeks} weeks" if weeks else "red",
                "date": None}
    events = _ndjson("6-tasks/_data/task_events.ndjson")
    today_d = date.fromisoformat(today)
    for p in active_projects:
        idle = project_gauges.days_idle(p, tasks, events, today_d)
        if idle is not None and idle >= STALLED_PROJECT_DAYS:
            return {"kind": "stalled_project", "title": p.get("name") or p["id"], "detail": f"{idle} days idle",
                    "date": None}
    return None


def daily_sync(env, now):
    """Last finished run of scripts/daily-sync.sh, from the last DONE line of its log.
    `ok` is fail == 0. Stale when there is no DONE line or it is over SYNC_STALE_HOURS old."""
    path = Path(env.get("PFC_DAILY_SYNC_LOG") or os.environ.get("PFC_DAILY_SYNC_LOG") or DEFAULT_SYNC_LOG)
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        lines = []
    for line in reversed(lines):
        m = SYNC_DONE.match(line)
        if m:
            when = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}")
            return {"last_run": when.isoformat(), "ok": int(m.group(4)) == 0,
                    "stale": now - when > timedelta(hours=SYNC_STALE_HOURS)}
    return {"last_run": None, "ok": None, "stale": True}


def sync_needs_look(sync):
    """The sync needs a look when it failed, has gone stale, or never ran: the same
    states the footer words in red. The home page then lists it under What needs you."""
    return not (sync["ok"] and not sync["stale"])


def build_home(env, now):
    today = now.date().isoformat()
    values = _values_list()
    visions = _visions(values)
    vod = rotate(visions, today)
    target = rate_target_date(now)
    target_row = next((r for r in _ndjson("data/day-tracking.ndjson") if r.get("date") == target), {})
    anchors = [g for g in _ndjson("data/grounding.ndjson")
               if g.get("status") == "active" and not g.get("retired_date")]
    questions = _questions()
    # Impact/urgency code first (AA before AB), red first only as the tiebreak: the
    # Focus list's priority scheme (root AGENTS.md), same order as Trello's render_focus.
    focus = sorted(status_rows(REPO, today),
                   key=lambda r: (r.get("code") or "CC", FOCUS_ORDER.get(r["status"], 3)))
    tasks = _ndjson("6-tasks/_data/tasks.ndjson")
    open_tasks = [t for t in tasks if t.get("status") == "open"]
    open_ids = {t["id"] for t in open_tasks}
    projects = {p["id"]: p for p in _ndjson("5-projects/_data/projects.ndjson")}
    focus_links = {f["id"]: f for f in _ndjson("4-focus/_data/focus.ndjson")}
    # Parked and resting focuses are off every list: a wall of paused things reads as things
    # not done. They stay in one folded line on the web page and in the quarterly re-pick.
    parked_focuses = [{"id": f["focus_id"], "title": f["title"],
                       "label": focus_slots.rest_label(focus_links.get(f["focus_id"], {}))} for f in focus if f.get("parked")]
    focus = [{**f, "slot": focus_links.get(f["focus_id"], {}).get("slot")} for f in focus if not f.get("parked")]
    focus_rows = [{**focus_links.get(f["focus_id"], {}), "title": f["title"]} for f in focus]
    ctx = (projects, focus_rows, visions)
    open_by_id = {t["id"]: t for t in open_tasks}
    # Deferred tasks are parked out of every pool (config/task_schema.yaml `deferred`).
    ready = task_rank.rank([t for t in open_tasks if not t.get("deferred") and not _is_blocked(t, open_ids)], today)
    evening = now.hour >= EVENING_HOUR
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    # Work tasks are on the Work tab only.
    personal = [t for t in open_tasks if not is_work_task(t, projects)]
    needs_you = _needs_you(personal, focus, today)
    records = _ndjson("6-tasks/_data/daily-focus.ndjson")

    areas, plate = _areas(today)
    body = _body(today)
    focus = [{**f, "projects": _focus_projects(f["focus_id"], focus_links.get(f["focus_id"]), projects, visions),
              # Red CHRONIC_DAYS or more (weeks_red counts whole red weeks, capped at 8).
              "chronic": f["status"] == "red" and not f.get("parked") and f.get("weeks_red", 0) * 7 >= CHRONIC_DAYS}
             for f in focus]
    for tier in {f.get("tier") for f in focus}:
        _mark_chronic([f for f in focus if f.get("tier") == tier], lambda f: f["weeks_red"])
    home = {
        "date": today,
        "evening": evening,
        "values": values,
        "visions": [{k: v[k] for k in ("id", "title", "area")} for v in visions],
        "vision_of_day": {k: vod[k] for k in ("id", "title", "value")} if vod else None,
        "focus": focus,
        "focus_of_day": _focus_of_day(focus, focus_links, visions, today),
        "body": body,
        "focuses": _focuses(focus),
        "parked_focuses": parked_focuses,
        "repick_nudge": _repick_nudge(focus),
        # Sundays only: ten minutes of the focus whose turn is next, so the skill does not fade.
        "keep_alive": focus_slots.keep_alive(list(focus_links.values()), today),
        "questions": questions,
        "question_of_day": rotate(questions, today),
        "areas": areas,
        # Free waking hours against the time items' hours this week (area_items.py), or None without items.
        "plate": plate,
        # None while parked (config/automation_config.yaml household_parked).
        "household": None if household_parked() else _lights("2-areas/_data/household-status.ndjson", today),
        "projects": _projects(list(projects.values()), ready, tasks, _ndjson("6-tasks/_data/task_events.ndjson"), today),
        "habits": _habits(today),
        "hand_habit": _hand_habit(today),
        "needs_you": needs_you,
        # Today's menu all day, so its Done buttons stay through the evening.
        "menu": _home_menu(today, records, open_by_id, ctx),
        # Tomorrow's menu, from EVENING_HOUR on.
        "tomorrow_menu": _home_menu(tomorrow, records, open_by_id, ctx) if evening else None,
        "handoffs": [_row(t, ctx) for t in ready
                     if t.get("agent_doable") == "yes" and not is_work_task(t, projects)][:HANDOFF_COUNT],
        "offer_open_day": evening and now.weekday() in (4, 5),
        "rate_target": {"date": target, "unrated": target_row.get("rating") is None},
        "welcome_back": _welcome_back(today),
        "anchors": [{"id": g["id"], "title": g["title"]} for g in anchors],
        "pulse": _pulse(today),
        "trends": _trends(today),
        "week": _week(today),
        "week_fetched_at": week_fetched_at(),
        "health_changed_at": health_changed_at(),
        # Open task id -> the project it is listed under, and the ids on the Work tab.
        "project_of": {t["id"]: p["id"] for t in open_tasks if (p := project_home(t, projects))},
        "work_ids": [t["id"] for t in open_tasks if is_work_task(t, projects)],
        "tour_look": _tour_look(areas, focus, _active_projects(list(projects.values())), tasks, today),
        "daily_sync": daily_sync(env, now),
    }
    home["project_steps"] = project_steps(home["projects"]["active"])
    home["sync_needs_look"] = sync_needs_look(home["daily_sync"])
    _tag_menu(home)
    # The one review every surface shows, as its form (review_forms.current_review).
    try:
        import review_forms
        home["review"] = review_forms.current_review(home, today, repo=REPO)
    except Exception:  # noqa: BLE001 — the page still renders without it
        home["review"] = None
    return home
