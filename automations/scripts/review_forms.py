#!/usr/bin/env python3
"""The one due rolling review, as a fill-in form every surface can show.

    python3 automations/scripts/review_forms.py [--today YYYY-MM-DD] [--id REVIEW_ID]
    python3 automations/scripts/review_forms.py --finish REVIEW_ID --shown ROW,ROW
    python3 automations/scripts/review_forms.py --auto-stamp [--dry-run]
    python3 automations/scripts/review_forms.py --agent-due

Reviews run one at a time. The home page's "What needs you" card, the web Review page,
Trello, TRMNL, the optional reMarkable `4 - Review` page, the evening check-in and
`/pfc-review` all show the review `current_review` picks, as the same form. Answers go to
`/pfc-review <id> answers <json>`, which applies them and calls `--finish`.

**Which review.** The four big reviews first: weekly, monthly, quarterly and yearly each
have a window (`WINDOWS`) and one or more parts, the ledger rows whose `part_of` names it,
in `part` order. While a window is open its next unanswered part is the review up now;
when two overlap, the one that closes first. When it closes, an unanswered part waits for
the next window (`--auto-stamp` notes the date in `missed`, for pfc-usage-audit). Then a
flagged review. Then the due ones: never done first, and the tiers take turns, so an old
monthly review can't hold back every weekly one.

A form has at most `MAX_ROWS` rows, and no surface shows a count of due reviews or how
late one is: a visible backlog is a reason to stop looking.

**Modes** (`mode` on the ledger row):

- `sample`: the rows that most need a look, stamped after one sitting. The rows shown go
  to `seen`, so the next sitting brings others; after every row, the round starts over.
- `full`: reaches every row, `MAX_ROWS` a sitting, and is stamped on the last one.
- `agent`: done from the data by `/pfc-review agent-run` (the daily sync, or by hand), and
  shown only when it leaves a `flag`, one sentence that needs the user. A run that fails
  is recorded (`failed_on`), not stamped, so it is tried again.

A due review whose form asks nothing is never shown; `--auto-stamp` stamps it.

A form is a list of sections: `choices` (rows that share a set of options, each with an
optional note) and `prompt` (a question with room to write, always optional). Answers:

    {"review": "<id>", "choices": {"<row id>": "<option>"},
     "notes": {"<row id>": "<text>"}, "prompts": {"<prompt id>": "<text>"},
     "shown": ["<row id>", ...]}

A row or prompt left blank is not an answer; the procedure leaves that item alone.
"""

import argparse
import json
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
REPO = SCRIPT_DIR.parents[1]

LEDGER = "data/review-ledger.ndjson"
MAX_ROWS = 3
NOT_MOVING = "not-moving"  # keeps no `seen`: its rows may come back next week
NEVER = "2000-01-01"  # the seed ledger's "never done"

# When each big review opens, how many days it stays open, and how many days before that a
# part still counts as done for it. The dates never put two quarterly-or-longer ones together.
WINDOWS = {
    "weekly": {"name": "Weekly review", "days": 2, "early": 0},  # Sunday and Monday
    "monthly": {"name": "Monthly review", "day": 4, "months": range(1, 13), "days": 5, "early": 7},
    "quarterly": {"name": "Quarterly review", "day": 9, "months": (1, 4, 7, 10), "days": 7, "early": 30},
    "yearly": {"name": "Yearly review", "day": 16, "months": (1,), "days": 21, "early": 60},
}
GREEN_WEEKS_FOR_STEP = 4  # green weeks running before a ramp habit is offered its next step
FLAG_OPTIONS = ["Do it", "Not now"]
# Flagged reviews whose own rows are what needs the user: the flag is the intro.
FLAG_OPENS_SAMPLE = {"hypotheses-review"}
TIER_INTRO = {"weekly": "A weekly review.", "monthly": "A monthly review.", "quarterly": "A quarterly review.",
              "yearly": "A yearly review."}
KEEP_OR_CHANGE = ["Still right", "Change"]
# The yearly review: part -> (title, [(row id, question, detail, options)]).
YEARLY = {
    "yearly-look-back": ("Looking back on {year}", [
        ("went-well", "What went well in {year}?", "a few words", []),
        ("went-badly", "What did not go well?", "a few words", []),
        ("changed", "What changed about you or your life?", "a few words", [])]),
    "yearly-values": ("Your values", [
        ("values", "Are these still your values, in this order?", "{values}", KEEP_OR_CHANGE),
        ("lived", "Which value did you live most in {year}?", "one or two", []),
        ("missing", "Which value got too little?", "one or two", [])]),
    "yearly-areas": ("Your life areas", [
        ("statements", "Do your area statements still fit?", "Change: write which one", KEEP_OR_CHANGE),
        ("strong-area", "Which area of your life is going best?", "", []),
        ("thin-area", "Which area needs more of you in {next}?", "", [])]),
    "yearly-visions": ("Your visions", [
        ("lean-in", "Which vision do you want to move in {next}?", "one is enough", []),
        ("let-go", "Is there one to let rest or drop?", "", []),
        ("new-want", "Is there something new you want out of life?", "", [])]),
    "yearly-direction": ("The year ahead", [
        ("matters-most", "What matters most in {next}?", "one thing", []),
        ("less-of", "What do you want less of?", "", []),
        ("system", "What should this system do differently for you?", "", [])]),
}
# Rows already asked this round (the ledger row's `seen`), left out of the form.
_SEEN = set()


def _ndjson(rel):
    p = REPO / rel
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def mode(row):
    """`sample` (the default) | `full` | `agent`."""
    return row.get("mode") or "sample"


def _done_on(row):
    """The day it was last done, or None when it never was."""
    day = row.get("last_done")
    return None if day in (None, NEVER) else day


def due_reviews(today):
    """Every due review in the order they come up: [(days past its cadence or None, row)].
    Never done first; then the tier whose latest review is oldest, and within it the one
    longest past its cadence. The number is for ordering and pfc-usage-audit only."""
    ledger, latest, due = _ndjson(LEDGER), {}, []
    for r in ledger:
        latest[r.get("tier")] = max(latest.get(r.get("tier"), ""), _done_on(r) or "")
    for r in ledger:
        done = _done_on(r)
        past = (date.fromisoformat(today) - date.fromisoformat(done)).days - r["cadence_days"] if done else None
        if past is None or past >= 0:
            due.append((past, r))
    due.sort(key=lambda x: (x[0] is not None, latest[x[1].get("tier")], -(x[0] or 0)))
    return due


# ---------------------------------------------------------------- the four big reviews
def last_window(big, today):
    """(first day, last day) of the latest window of `big` that has opened by `today`."""
    w, first = WINDOWS[big], date.fromisoformat(today)
    if big == "weekly":
        first -= timedelta(days=(first.weekday() + 1) % 7)  # the latest Sunday
    else:
        while first.day != w["day"] or first.month not in w["months"]:
            first -= timedelta(days=1)
    return first, first + timedelta(days=w["days"] - 1)


def _parts(ledger, big):
    return sorted((r for r in ledger if r.get("part_of") == big), key=lambda r: r["part"])


def _part_done(row, first):
    """Answered for the window that opened on `first`, with no flag left waiting."""
    since = (first - timedelta(days=WINDOWS[row["part_of"]]["early"])).isoformat()
    return not row.get("flag") and (_done_on(row) or "") >= since


def open_parts(today):
    """The unanswered parts of every big review whose window is open, in order."""
    ledger, out = _ndjson(LEDGER), []
    for big in WINDOWS:
        first, last = last_window(big, today)
        if today <= last.isoformat():
            out += [(last, r) for r in _parts(ledger, big) if not _part_done(r, first)]
    return [r for _, r in sorted(out, key=lambda x: x[0])]


def missed_parts(today):
    """[(review id, the window's first day)] for each part left unanswered in the latest
    closed window and not recorded yet. A part never done yet is not missed: a new repo
    has no history."""
    ledger, out = _ndjson(LEDGER), []
    for big in WINDOWS:
        first, last = last_window(big, today)
        if today <= last.isoformat():  # still open: look at the one before it
            first, last = last_window(big, (first - timedelta(days=1)).isoformat())
        day = first.isoformat()
        out += [(r["id"], day) for r in _parts(ledger, big)
                if _done_on(r) and not _part_done(r, first) and day not in (r.get("missed") or [])]
    return out


# ---------------------------------------------------------------- form pieces
def _choices(title, options, rows, note=False, hint=None):
    """Every row not yet seen this round; `_sitting` cuts the form to one sitting."""
    return {"kind": "choices", "title": title, "options": options, "rows": [r for r in rows if r["id"] not in _SEEN],
            "note": note, "hint": hint}


def _prompt(pid, question, lines=4):
    return {"kind": "prompt", "id": pid, "question": question, "lines": lines}


def _row(rid, title, detail="", light=None):
    """A form row; `light` (red, yellow, green) is its coloured mark where one is drawn."""
    row = {"id": rid, "title": str(title), "detail": str(detail or "")}
    if light in ("red", "yellow", "green"):
        row["light"] = light
    return row


def _days_ago(day, today):
    n = (date.fromisoformat(today) - date.fromisoformat(day)).days
    return "today" if n <= 0 else ("1 day ago" if n == 1 else f"{n} days ago")


def _schema():
    import yaml
    path = REPO / "config/habit_schema.yaml"
    return (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}


def _answered_items():
    """(area items by id, each one's latest answer)."""
    from area_items import latest_answers
    return ({i["id"]: i for i in _ndjson("2-areas/_data/area-items.ndjson")},
            latest_answers(_ndjson("2-areas/_data/area-checkins.ndjson")))


def _answer_row(iid, title, answers, today):
    """(sort key, row) for an area item asked by hand: the last answer and its age. An old
    answer keeps its light; one never answered sorts as the oldest."""
    from area_items import ANSWER_LIGHT
    a = answers.get(iid) or {}
    detail = f"{a['answer'].title()}, {_days_ago(a['date'], today)}" if a.get("answer") else "Not answered yet"
    return a.get("date") or "", _row(iid, title, detail, ANSWER_LIGHT.get(a.get("answer")))


def _habit_review(today):
    """Measured habits that earned their next ramp step, then how the hand-rated ones are
    going, oldest answer first. A red measured habit comes up in "Not moving" instead."""
    from focus_status import consecutive_green_weeks
    from habit_kinds import hand_habits, kind, started
    from web_data import habit_title
    schema, ready = _schema(), []
    for block, cadence, per in (("daily_habits", "daily", "a week"), ("monthly_habits", "monthly", "a month")):
        logs = _ndjson(f"7-habits/_data/habits-{cadence}.ndjson")
        for hb in schema.get(block) or []:
            target = (hb.get("ramp") or {}).get("target")
            if not hb.get("active", True) or kind(hb) != "measured" or not target or hb["frequency"] >= target:
                continue
            if consecutive_green_weeks(logs, hb["id"], today, hb["frequency"], cadence,
                                       started=started(hb)) >= GREEN_WEEKS_FOR_STEP:
                ready.append(_row(hb["id"], habit_title(hb["id"]), f"Green {GREEN_WEEKS_FOR_STEP} weeks running: "
                                  f"ready to go from {hb['frequency']} to {hb['frequency'] + 1} {per}", "green"))
    items, answers = _answered_items()
    asked = dict.fromkeys(hb["item"] for hb in hand_habits(schema) if hb.get("item"))
    hand = sorted((_answer_row(i, (items.get(i) or {}).get("title") or i, answers, today) for i in asked),
                  key=lambda x: x[0])
    return [_choices("Habits ready for more", ["Keep", "Next step"], ready, note=True,
                     hint="Next step: one more each week (each month for a monthly habit). "
                          "Write a number on the line to pick the new target."),
            _choices("How is this one going?", ["Green", "Yellow", "Red"], [r for _, r in hand], note=True)]


def _yearly(review_id, h, today):
    day = date.fromisoformat(today)
    year = day.year - (day.month < 7)  # the year just ended, while the window is open
    fill = {"year": year, "next": year + 1, "values": " · ".join(h.get("values") or [])}
    title, rows = YEARLY[review_id]
    out = []
    for opts in (KEEP_OR_CHANGE, []):
        got = [{**_row(rid, q.format(**fill), d.format(**fill)), "lines": 1 if o else 4}
               for rid, q, d, o in rows if o == opts]
        if got:
            out.append(_choices(title.format(**fill) if not out else "In a few words", opts, got, note=True))
    return out


# ---------------------------------------------------------------- one builder per review
def build_form(review_id, h, today):
    """The sections for one review, from the home page dict `h` plus a few files: every
    row not yet seen this round, in the order to ask them (`_sitting` takes the first few)."""
    tasks = {t["id"]: t for t in _ndjson("6-tasks/_data/tasks.ndjson")}
    projects = {p["id"]: p for p in _ndjson("5-projects/_data/projects.ndjson")}
    focus_rows = [f for rows in (h.get("focuses") or {}).values() for f in rows]

    if review_id == "stale-task-triage":
        # Slipped tasks only, oldest first; a slipped project comes up in "Not moving".
        import revive_watchlist
        items = [i for i in revive_watchlist.compose_watchlist(REPO, date.fromisoformat(today))
                 if i.item_type == "task" and i.item_id in tasks]
        items.sort(key=lambda i: (tasks[i.item_id].get("created") or "", i.item_id))
        rows = [_row(i.item_id, tasks[i.item_id].get("description") or i.item_id, i.detail) for i in items]
        return [_choices("Slipped tasks, oldest first", ["Keep", "This week", "Park", "Drop"], rows, note=True,
                         hint="Keep: leave as is. This week: schedule it now. Park: pause it. Drop: remove it.")]

    if review_id == "tasks-missing-area":
        areas = [r["key"] for r in (h.get("areas") or {}).get("rows") or []]
        rows = [_row(t["id"], t.get("description") or t["id"]) for t in tasks.values()
                if t.get("status") == "open" and not t.get("area") and (t.get("project") or "none") == "none"]
        return [_choices("Open tasks with no area: write the area on the line", [], rows, note=True,
                         hint="Areas: " + ", ".join(areas))]

    if review_id == "not-moving":
        import not_moving
        return [_choices(s["title"], s["options"], [_row(r["id"], r["title"], r["detail"]) for r in s["rows"]], note=True,
                         hint=s["hint"]) for s in not_moving.sections(REPO, today)]

    if review_id == "focus-repick":
        def detail(f):
            return (f"{f.get('light')}, " + (f"{f['primary']['completed']} of {f['primary']['target']} this window"
                                             if f.get("primary") else "no measured habit")
                    + (f", red {f['weeks_red']} weeks" if f.get("weeks_red") else ""))
        rows = [_row(f["focus_id"], f["title"], detail(f), f.get("light")) for f in focus_rows]
        rows += [_row(f["id"], f["title"], f["label"]) for f in h.get("parked_focuses") or []]
        return [_choices("Your focuses", ["Keep", "Park", "Retire", "Graduate"], rows, note=True,
                         hint="One focus per slot; classes and lessons have no limit. Park: pause. "
                              "Retire: done with it. Graduate: it became a foundation."),
                _prompt("new-focuses", "Optional: a new focus for this quarter? Name it, its area "
                        "and the slot it takes.", 2)]

    if review_id == "habit-rate":
        return _habit_review(today)

    if review_id == "values-alignment":
        values = h.get("values") or []
        rows = [_row(p["id"], p["name"]) for p in projects.values() if p.get("active") and not p.get("values")]
        return [_choices("Active projects with no values: write the values on the line", [], rows, note=True,
                         hint="Values: " + ", ".join(values))]

    if review_id == "life-wheel":
        items, answers = _answered_items()
        # An item a hand-rated habit uses is asked in the habit review, never twice.
        from habit_kinds import hand_habits
        taken = {hb.get("item") for hb in hand_habits(_schema())}
        areas = (h.get("areas") or {}).get("rows") or []
        rows = [_answer_row(it["id"], f"{area['label']}: {items[it['id']]['question']}", answers, today)
                for area in areas for it in area.get("items") or []
                if (items.get(it["id"]) or {}).get("question") and not it.get("source") and not it.get("ended")
                and it["id"] not in taken]
        if items:
            rows.sort(key=lambda x: x[0])
            return [_choices("Your life areas, oldest answers first", ["Good", "Okay", "Rough"], [r for _, r in rows], note=True)]
        # No area items yet: rate each area by hand, worst first. With no rating at all the
        # areas are the 2-areas/ folders, so a new repo can start.
        manual = [_row(r["key"], r["label"], r.get("light") or "", r.get("light")) for r in areas]
        if not manual:
            manual = [_row(d.name, d.name.replace("-", " ").title())
                      for d in sorted((REPO / "2-areas").glob("*/")) if not d.name.startswith(("_", "."))]
        return [_choices("Your life areas: rate each one", ["Green", "Yellow", "Red"], manual, note=True,
                         hint="Write what is behind a yellow or red on the line.")]

    if review_id == "vision-activation":
        rows = [_row(v["id"], v["title"]) for v in h.get("visions") or []]
        return [_choices("Visions", ["Lean in", "Let rest", "Reword", "Retire"], rows, note=True,
                         hint="Lean in: give it a focus or project now. Let rest: it waits, which is fine. "
                              "Reword: write the new wording on the line. Retire: it no longer fits.")]

    if review_id == "insights-review":
        # Full text, never cut: a clipped insight can't be judged.
        rows = [_row(i["id"], i.get("insight", "")) for i in _ndjson("data/insights.ndjson")
                if i.get("status") == "active"]
        return [_choices("Active insights", ["Keep", "Archive", "Make a task"], rows, note=True)]

    if review_id == "hypotheses-review":
        rows = [_row(x["id"], x.get("hypothesis", ""), f"last looked at {x.get('last_reviewed') or 'never'}")
                for x in _ndjson("data/hypotheses.ndjson") if x.get("status") == "active"]
        rows.sort(key=lambda r: r["detail"])
        return [_choices("Active hypotheses, oldest look first", ["Still testing", "It holds", "Doesn't hold"],
                         rows, note=True, hint="It holds: graduate it to a finding. Nothing is archived without you.")]

    if review_id == "household-status":
        if h.get("household") is None:  # parked in config/automation_config.yaml
            return []
        rows = [_row(r["key"], r["label"], f"{r['light']}" + (f": {r['note']}" if r.get("note") else ""), r.get("light"))
                for r in h["household"].get("rows") or []]
        if not rows:
            return [_prompt("rooms", "No house areas rated yet. Name each one (kitchen, garage, yard...) with its "
                            "light, green, yellow or red, and what is behind a yellow or red.", 6)]
        return [_choices("House areas, worst first", ["Green", "Yellow", "Red"], rows, note=True,
                         hint="Write what is behind a yellow or red on the line; a red gets a task.")]

    if review_id == "findings-alignment":
        rows = [_row(x["id"], x.get("finding", ""), x.get("domain") or "")
                for x in _ndjson("data/findings.ndjson") if x.get("status") == "active"]
        return [_choices("Active findings", ["Still holds", "Superseded"], rows, note=True,
                         hint="Superseded: write what replaced it on the line.")]

    if review_id == "day-trend-peek":
        days = [d for d in _ndjson("data/day-tracking.ndjson") if d.get("rating") is not None][-7:]
        lines = ", ".join(f"{date.fromisoformat(d['date']).strftime('%a')} {d['rating']}" for d in days)
        return [_choices("This week", ["Looks fine", "Worth a look"],
                         [_row("week", "Your last rated days", lines)] if days else [], note=True,
                         hint="Worth a look: Claude digs into why. Write what to look at on the line, if you know.")]

    if review_id == "trend-analysis":
        order = {"red": 0, "yellow": 1}
        rows = [_row("trend-" + re.sub(r"[^a-z0-9]+", "-", t["name"].lower()).strip("-"), t["name"], t.get("why"), t.get("light"))
                for t in sorted(h.get("trends") or [], key=lambda t: order.get(t.get("light"), 2))]
        return [_choices("Last 30 days", ["Fine", "Try to change", "Ignore"], rows, note=True,
                         hint="Try to change: Claude turns it into one small step for the next month.")]

    if review_id == "revive-outcomes":
        cutoff = (date.fromisoformat(today) - timedelta(days=30)).isoformat()
        known = {t["id"]: t for t in _ndjson("6-tasks/_data/tasks-archive.ndjson")} | tasks | projects
        rows = []
        for ev in _ndjson("data/revive-events.ndjson"):
            if ev.get("date", "") > cutoff or ev.get("outcome") is not None:
                continue
            rec = known.get(ev["item_id"]) or {}
            rows.append(_row(ev["id"], rec.get("description") or rec.get("name") or ev["item_id"],
                             f"revived {ev['date']}; now {rec.get('status') or 'not found'}"))
        return [_choices("Revived a month or more ago", ["Still open", "Done", "Dropped", "Slipped again"], rows, note=True,
                         hint="Still open: alive and moving. Slipped again: it stalled after the revive.")]

    if review_id == "usage-audit":
        import feature_use
        rows = []
        for f in feature_use.build(date.fromisoformat(today)).get("features") or []:
            if f.get("verdict") in ("keep", "on demand"):
                continue
            rc = f.get("recent") or {}
            rows.append(_row(f["id"], f["title"], f"used {rc.get('count')} of {rc.get('expected')} in 30 days; "
                             f"suggested: {f.get('verdict')}"))
        return [_choices("Parts of the system you're using less", ["Use it", "Less often", "Change it", "Cut it"], rows,
                         note=True, hint="Change it: write what on the line, or leave it blank for Claude to suggest.")]

    if review_id == "vision-brainstorm":
        rows = [_row(b["id"], b.get("text", ""), b.get("area", ""))
                for b in _ndjson("3-visions/_data/vision-brainstorm.ndjson") if b.get("status") == "raw"]
        return [_choices("From your last brainstorm, still open", ["Make it a vision", "Make it a project", "Later", "Drop"], rows),
                _prompt("wants", "Optional: anything new you want out of life? One per line.", 6)]

    if review_id == "strengths-refresh":
        return [_choices("This quarter", ["No change", "Yes"],
                         [_row("strengths", "A new test result, or a big change in how you work?", "Yes: write it on the line")],
                         note=True)]

    if review_id in YEARLY:
        return _yearly(review_id, h, today)

    return [_choices("This review", ["Looks fine", "Something to change"],
                     [_row("review", "Anything to change here?", "write it on the line")], note=True)]


def _build(row, h, today, seen):
    global _SEEN
    saved, _SEEN = _SEEN, set(seen)
    try:
        return build_form(row["id"], h, today)
    finally:
        _SEEN = saved


def _count(sections):
    return sum(len(s["rows"]) for s in sections if s["kind"] == "choices")


def _asks(sections):
    return any(s["kind"] == "prompt" or s["rows"] for s in sections)


def _round_seen(row, h, today):
    """The rows already asked this round; none once a sample review has asked every row."""
    seen = list(row.get("seen") or [])
    return [] if seen and mode(row) == "sample" and not _count(_build(row, h, today, seen)) else seen


def _sitting(sections, review_mode):
    """The first MAX_ROWS rows across the sections. A full pass keeps its prompts for the
    sitting that reaches the last row."""
    out, left = [], MAX_ROWS
    unfinished = review_mode == "full" and _count(sections) > MAX_ROWS
    for s in sections:
        if s["kind"] == "prompt":
            if not unfinished:
                out.append(s)
        elif left and s["rows"]:
            out.append({**s, "rows": s["rows"][:left]})
            left -= len(out[-1]["rows"])
    return out


def _form(row, h, today):
    flag, label, intro = row.get("flag"), row["label"], TIER_INTRO.get(row.get("tier"), "")
    sections = []
    if not flag or row["id"] in FLAG_OPENS_SAMPLE:
        sections = _sitting(_build(row, h, today, _round_seen(row, h, today)), mode(row))
    if flag:
        intro = flag
        if not _count(sections):
            intro, sections = TIER_INTRO.get(row.get("tier"), ""), [_choices(label, FLAG_OPTIONS, [_row("flag", flag)])]
    big = row.get("part_of")
    if big:
        last = last_window(big, today)[1]
        if today <= last.isoformat():
            total = len(_parts(_ndjson(LEDGER), big))
            label = WINDOWS[big]["name"] + (f", part {row['part']} of {total}" if total > 1 else "") + f": {label}"
            intro = f"Open through {last.strftime('%A, %B')} {last.day}." + (f" {flag}" if flag else "")
        else:
            big = None
    return {"id": row["id"], "label": label, "tier": row.get("tier"), "mode": mode(row), "big": big,
            "intro": intro, "sections": sections}


def current_review(h, today, review_id=None, repo=None):
    """The one review to show now, with its form; None when nothing asks anything.
    `review_id` picks one by id, due or not. `repo` reads another checkout."""
    global REPO
    if repo is not None and Path(repo) != REPO:
        saved, REPO = REPO, Path(repo)
        try:
            return current_review(h, today, review_id)
        finally:
            REPO = saved
    ledger = _ndjson(LEDGER)
    if review_id:
        row = next((r for r in ledger if r["id"] == review_id), None)
        return _form(row, h, today) if row else None
    small = [r for r in ledger if r.get("flag")]  # a flagged one, due or not
    small += [r for _, r in due_reviews(today) if not r.get("part_of") and not r.get("flag")]
    for row in open_parts(today) + small:
        if mode(row) == "agent" and not row.get("flag"):
            continue  # an agent run does it
        form = _form(row, h, today)
        if _asks(form["sections"]):
            return form
    return None


def _write(cmd):
    """One `web_write.py` change (it commits and pushes the ledger)."""
    subprocess.run([sys.executable, str(SCRIPT_DIR / "web_write.py"), *cmd], cwd=REPO, check=False)


def finish(review_id, shown, h, today):
    """After a form's answers are applied: stamp it, and record the rows it showed so the
    next sitting brings others. A full pass with rows left is not stamped. Returns the
    web_write commands run."""
    row = next((r for r in _ndjson(LEDGER) if r["id"] == review_id), None)
    if row is None:
        raise SystemExit(f"no review {review_id}")
    done = list(dict.fromkeys([*_round_seen(row, h, today), *shown]))
    stamp, cmds = ["stamp-review", review_id], []
    if row.get("flag") or review_id == NOT_MOVING or mode(row) == "agent":
        cmds = [stamp]
    else:
        left = _count(_build(row, h, today, done))
        if mode(row) == "full":
            cmds = [["review-seen", review_id, *done]] if left and shown else [stamp]
        else:
            cmds = [stamp]
            want = done if left else []  # every row asked: the round starts over
            if want != (row.get("seen") or []):
                cmds.append(["review-seen", review_id, *want])
    for cmd in cmds:
        _write(cmd)
    return cmds


def auto_stamp(h, today, dry_run=False):
    """Stamp every due review whose form asks nothing, so it never waits; agent-run ones
    are left to the agent. Returns their ids."""
    rows = open_parts(today) + [r for _, r in due_reviews(today) if not r.get("part_of")]
    ids = [r["id"] for r in rows if mode(r) != "agent" and not r.get("flag") and not _asks(_build(r, h, today, []))]
    if not dry_run:
        for rid in ids:
            _write(["stamp-review", rid])
    return ids


def agent_due(today):
    """The due agent-run reviews' ids, in order (`/pfc-review agent-run`)."""
    return [r["id"] for _, r in due_reviews(today) if mode(r) == "agent"]


def load_home(today=None):
    """`home_data.build_home` the way `web_data.py --home` calls it."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import home_data
    from trmnl_push import load_env
    env = load_env()
    now = datetime.now(ZoneInfo(env.get("LOCAL_TZ", "America/Denver"))).replace(tzinfo=None)
    if today:
        now = datetime.combine(date.fromisoformat(today), now.time())
    return home_data.build_home(env, now)


def answers_prompt(review, answers):
    """The command that applies a filled form, the same from every surface."""
    return f"/pfc-review {review['id']} answers {json.dumps(answers, ensure_ascii=False)}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--today")
    ap.add_argument("--id")
    ap.add_argument("--finish", metavar="REVIEW_ID",
                    help="after applying answers: stamp it, or keep a full pass due while rows are left")
    ap.add_argument("--shown", default="", help="with --finish: comma-separated row ids the form showed")
    ap.add_argument("--auto-stamp", action="store_true",
                    help="note missed big reviews, then stamp every due review with nothing to ask")
    ap.add_argument("--dry-run", action="store_true", help="with --auto-stamp: list them, change nothing")
    ap.add_argument("--agent-due", action="store_true", help="list the due agent-run reviews, one id a line")
    args = ap.parse_args(argv)
    h = load_home(args.today)
    if args.agent_due:
        print("\n".join(agent_due(h["date"])))
        return
    if args.auto_stamp:
        for rid, day in [] if args.dry_run else missed_parts(h["date"]):
            _write(["review-missed", rid, day])
        print(json.dumps(auto_stamp(h, h["date"], dry_run=args.dry_run)))
        return
    if args.finish:
        print(json.dumps(finish(args.finish, [s for s in args.shown.split(",") if s], h, h["date"])))
        return
    json.dump(current_review(h, h["date"], args.id), sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == "__main__":
    main()
