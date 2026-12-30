#!/usr/bin/env python3
"""The weekly "Not moving" review: one thing that is not moving, and one change to try.

    python3 automations/scripts/not_moving.py                       # this week's form sections, as JSON
    python3 automations/scripts/not_moving.py --candidates          # everything not moving, in order
    python3 automations/scripts/not_moving.py --apply '<answers>'   # save a filled form's answers
    python3 automations/scripts/not_moving.py --words ITEM "text"   # a better change for this week's item
    python3 automations/scripts/not_moving.py --walkthrough         # a trial waiting for its first use together
    python3 automations/scripts/not_moving.py --walked WW_ID        # that first use happened

The rule: before you drop something, make sure you really tried it. So what is offered
depends on how often it was used:

    trial   used on fewer than TRIED_USES days     two weeks, the first use done together
    change  used that often, now not moving        one change, checked after four weeks
    drop    two tried changes did not work         drop it, or swap it for something else
    swap    unused for YEAR_DAYS days              the same

An item is a live pursuit, an active project under no pursuit, a measured habit, or a
feature of this system (feature_use.py). Parked and resting ones are left out. Every
accepted offer is a row in data/what-works.ndjson; when its `review_on` comes, that check
takes the week's turn. `never-started` is not a failure.

Read only except `--apply`, `--words` and `--walked`, which write files and commit nothing
(the skill that ran them commits).
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import feature_use  # noqa: E402
import focus_slots  # noqa: E402
import focus_status  # noqa: E402
import habit_kinds  # noqa: E402
from ndjson_file import NdjsonFile  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
FOCUS, PROJECTS = "4-focus/_data/focus.ndjson", "5-projects/_data/projects.ndjson"
HABITS = {c: f"7-habits/_data/habits-{c}.ndjson" for c in ("daily", "monthly")}
WHAT_WORKS = "data/what-works.ndjson"
CHECKINS = "data/focus-checkins.ndjson"  # weekly session counts for the shared slot
STATE = "data/not-moving.json"           # snoozed items, and the words written for this week's one

TRIED_USES, FAILS_TO_DROP = 5, 2
YEAR_DAYS, NEW_FEATURE_DAYS = 365, 14
TRIAL_DAYS, CHANGE_DAYS, SNOOZE_DAYS = 14, 28, 28
FEATURE_FLOOR = 0.20
FOCUS_IDLE_DAYS, CLASS_IDLE_DAYS, PROJECT_IDLE_DAYS = 28, 21, 30
HABIT_RED_WEEKS = 4
CLASS_SLOT = "scheduled"
WORDS_MAX = 160

TRY, NOT_NOW, DROP = OFFER_OPTIONS = ["Try it", "Not now", "Drop it"]
CHECK_STATUS = {"Worked": "works", "Didn't work": "did-not-work", "Never started": "never-started"}
SWAP, STAY = TURN_OPTIONS = ["Swap", "4 more weeks"]
START, WAIT = EMPTY_OPTIONS = ["Start it", "Ask in 4 weeks"]
SESSION_OPTIONS = ["0", "1", "2", "3+"]
SESSIONS, TURN = "turn-sessions", "turn-swap"

# Judged by another kind below, or the same act as another row.
SKIP_FEATURES = {"focus-repick", "projects", "finish-from-menu", "reviews"}
FIRST_USE = {
    "choose-from-menu": "for 2 weeks, choose one task from the menu when you sit down to work",
    "day-rating": "for 2 weeks, rate yesterday when you first open the home page",
    "area-checkins": "for 2 weeks, answer one area question each weekend",
}
OFFERS = {
    "trial": {"feature": "for 2 weeks, use it once a week",
              "focus": "for 2 weeks, 10 minutes in its slot, twice a week",
              "project": "for 2 weeks, one 10-minute step a week",
              "habit": "for 2 weeks, do it once a week"},
    "change": {"feature": "once in the next 4 weeks, right after something you already do in the system",
               "focus": "10 minutes instead of a full session, for 4 weeks",
               "project": "finish one 10-minute step a week, for 4 weeks",
               "habit": "an easier target for 4 weeks"},
}


# ---------------------------------------------------------------- small helpers
def _rows(repo, rel):
    p = Path(repo) / rel
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()] if p.exists() else []


def _state(repo):
    p = Path(repo) / STATE
    return json.loads(p.read_text()) if p.exists() else {}


def _save_state(repo, state):
    p = Path(repo) / STATE
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, p)


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _plus(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def _yaml(repo, rel):
    p = Path(repo) / rel
    return (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}


def _system_start(repo):
    """The oldest day you did anything here: a feature cannot be unused before that."""
    dates = [str(r.get("timestamp") or "")[:10] for r in _rows(repo, "6-tasks/_data/task_events.ndjson")]
    dates += [str(r.get("date") or "") for rel in (*HABITS.values(), "data/day-tracking.ndjson") for r in _rows(repo, rel)
              if r.get("source") not in feature_use.AUTO_HABIT_SOURCES]
    return min((d for d in dates if len(d) == 10), default=None)


# ---------------------------------------------------------------- what each kind did
def _use_days(measure, d, start, end, cap=None):
    """How many separate days in [start, end] hold a use, counting no further than `cap`."""
    if start > end or not measure(d, feature_use.Window(start, end))[0]:
        return 0
    if start == end:
        return 1
    mid = start + (end - start) // 2
    n = _use_days(measure, d, start, mid, cap)
    return n if cap and n >= cap else n + _use_days(measure, d, mid + timedelta(1), end, cap)


def _last_use(measure, d, start, end):
    """The newest day in [start, end] that holds a use; None when there is none."""
    if start > end or not measure(d, feature_use.Window(start, end))[0]:
        return None
    if start == end:
        return start
    mid = start + (end - start) // 2
    return _last_use(measure, d, mid + timedelta(1), end) or _last_use(measure, d, start, mid)


def _features(repo, today):
    system_start = _system_start(repo)
    if not system_start:
        return []
    saved, feature_use.REPO = feature_use.REPO, Path(repo)
    try:
        d, out = feature_use.Data(date.fromisoformat(today)), []
        for fid, _group, title, measure, _core, _proof, since in feature_use.FEATURES:
            started = max(since or system_start, system_start)
            if fid in SKIP_FEATURES or _days(started, today) < NEW_FEATURE_DAYS:
                continue
            recent = feature_use.Window(d.today - timedelta(feature_use.RECENT_DAYS - 1), d.today).clamp(started)
            rate = feature_use.score(*measure(d, recent))
            if rate is None or rate >= FEATURE_FLOOR:
                continue
            first = date.fromisoformat(started)
            last = _last_use(measure, d, first, d.today)
            n = _use_days(measure, d, recent.start, d.today)
            out.append({"item": f"feature:{fid}", "kind": "feature", "title": title,
                        "uses": _use_days(measure, d, first, d.today, TRIED_USES),
                        "idle": (d.today - (last or first)).days,
                        "evidence": f"Used on {n} day{'' if n == 1 else 's'} in the last {recent.days}." if n
                        else f"Not used in the last {recent.days} days.",
                        "change": FIRST_USE.get(fid)})
        return out
    finally:
        feature_use.REPO = saved


def _measured(repo):
    schema = _yaml(repo, "config/habit_schema.yaml")
    for cadence in ("daily", "monthly"):
        for h in schema.get(f"{cadence}_habits") or []:
            if h.get("active", True) and habit_kinds.kind(h) == "measured":
                yield h, cadence


def _finished(project_id, tasks):
    """The days a task of this project was completed on."""
    return {t["completed"][:10] for t in tasks
            if t.get("project") == project_id and t.get("status") == "done" and t.get("completed")}


def _focuses_and_projects(repo, today):
    projects = {p["id"]: p for p in _rows(repo, PROJECTS)}
    tasks = _rows(repo, "6-tasks/_data/tasks.ndjson") + _rows(repo, "6-tasks/_data/tasks-archive.ndjson")
    logs = [r for rel in HABITS.values() for r in _rows(repo, rel) if r.get("completed") is True]
    starts = {h["id"]: habit_kinds.started(h) for h, _ in _measured(repo)}
    sessions = _rows(repo, CHECKINS)
    out, under_a_focus = [], set()
    for f in _rows(repo, FOCUS):
        if f.get("tier") != "pursuit" or f.get("retired_date"):
            continue
        under_a_focus |= set(f.get("projects") or [])
        a_class = f.get("slot") == CLASS_SLOT
        # A focus that only habits move is judged by its habits, except a class.
        if f.get("parked") or not (f.get("projects") or a_class):
            continue
        days = set().union(*[_finished(pid, tasks) for pid in f.get("projects") or []])
        begun = [f.get("slot_since") or f.get("created")]
        if a_class:
            mine = set(f.get("habits") or [])
            days |= {r["date"] for r in logs if r.get("habit_id") in mine}
            begun += [starts.get(h) for h in mine]
        counted = [c for c in sessions if c.get("focus_id") == f["id"] and c.get("count")]
        known = [d for d in (*begun, *days, *(c["date"] for c in counted)) if d]
        idle = _days(max(known), today) if known else 0
        if idle < (CLASS_IDLE_DAYS if a_class else FOCUS_IDLE_DAYS):
            continue
        out.append({"item": f"focus:{f['id']}", "kind": "focus", "title": f["title"],
                    "uses": len(days) + sum(c["count"] for c in counted), "idle": idle,
                    "evidence": f"{'No class' if a_class else 'Nothing finished'} in {idle} days.",
                    "change": "book the next class, or park it until there is one" if a_class else None})
    for p in projects.values():
        if p["id"] in under_a_focus or p.get("active") is not True or p.get("status") in ("done", "dropped", "parked"):
            continue
        days = _finished(p["id"], tasks)
        known = [d for d in (*days, p.get("started") or p.get("created")) if d]
        idle = _days(max(known)[:10], today) if known else 0
        if idle >= PROJECT_IDLE_DAYS:
            out.append({"item": f"project:{p['id']}", "kind": "project", "title": p.get("name") or p["id"],
                        "uses": len(days), "idle": idle, "evidence": f"Nothing finished in {idle} days.", "change": None})
    return out


def _habits(repo, today):
    from web_data import habit_title
    classes = {h for f in _rows(repo, FOCUS) if f.get("slot") == CLASS_SLOT for h in f.get("habits") or []}
    logs, out = {c: _rows(repo, rel) for c, rel in HABITS.items()}, []
    for h, cadence in _measured(repo):
        started = habit_kinds.started(h) or _system_start(repo)
        if h["id"] in classes or not started or started > today:  # a class is judged as its focus
            continue
        start = max(started, _plus(today, 1 - focus_status.WINDOW_DAYS))
        r = focus_status.habit_rate(logs[cadence], h["id"], start, today, h["frequency"], cadence)
        if cadence == "daily":
            red = focus_status.consecutive_red_weeks(logs[cadence], h["id"], today, h["frequency"], cadence,
                                                     started=started) >= HABIT_RED_WEEKS
        else:  # a twice-a-month habit is red most single weeks: judge the whole window
            red = _days(started, today) >= focus_status.WINDOW_DAYS and focus_status.light(r["rate"]) == "red"
        if not red:
            continue
        done = [e["date"] for e in logs[cadence] if e.get("habit_id") == h["id"] and e.get("completed") is True]
        out.append({"item": f"habit:{h['id']}", "kind": "habit", "title": habit_title(h["id"]), "uses": len(done),
                    "idle": _days(max(done, default=started), today),
                    "evidence": f"Done {r['completed']} of {r['target']} in the last 4 weeks.", "change": None})
    return out


# ---------------------------------------------------------------- the offer
def _offer(c, mine):
    """(state, the change to try) for one candidate; `mine` is its rows in the log, oldest first."""
    last = mine[-1].get("status") if mine else None
    if sum(1 for r in mine if r.get("status") == "did-not-work") >= FAILS_TO_DROP:
        return "drop", "You tried two changes and neither worked. Drop it, or write what to use instead and pick Try it."
    if c["idle"] >= YEAR_DAYS:
        return "swap", "It has gone unused for a year. Drop it, or write what to use instead and pick Try it."
    if c["uses"] < TRIED_USES:
        text = c["change"] or OFFERS["trial"][c["kind"]]
        return "trial", text + (", with me starting the first one with you" if last == "never-started" else "")
    if last == "did-not-work":
        return "change", "a smaller version than last time, at a different time of day, for 4 weeks"
    return "change", c["change"] or OFFERS["change"][c["kind"]]


def candidates(repo, today):
    """Everything not moving, in the order it would come up: live focuses, features never
    really tried, then the rest, longest idle first. Left out: an item being tried now, one
    you dropped, and one answered `Not now` in the last SNOOZE_DAYS days."""
    by_item, snoozed, out = {}, _state(repo).get("snoozed") or {}, []
    for r in _rows(repo, WHAT_WORKS):
        by_item.setdefault(r.get("item"), []).append(r)
    for c in _focuses_and_projects(repo, today) + _features(repo, today) + _habits(repo, today):
        mine = by_item.get(c["item"], [])
        trying = any(r.get("status") == "trying" for r in mine)
        if trying or (mine and mine[-1].get("status") == "dropped") or snoozed.get(c["item"], "") > today:
            continue
        c["state"], c["change"] = _offer(c, mine)
        out.append(c)

    def rank(c):
        return 0 if c["kind"] == "focus" else 1 if (c["kind"], c["state"]) == ("feature", "trial") else 2
    return sorted(out, key=lambda c: (rank(c), -c["idle"]))


def checks_due(repo, today):
    return sorted((r for r in _rows(repo, WHAT_WORKS)
                   if r.get("status") == "trying" and (r.get("review_on") or "9999") <= today), key=lambda r: r["review_on"])


def _input_habits(repo):
    return _yaml(repo, "config/focus.yaml").get("input_habits") or []


def _inputs_low(repo, today):
    """An input habit's last 7 days are under half of its 28 days before."""
    logs = _rows(repo, HABITS["daily"])

    def rate(hid, start, end, least):
        mine = [e for e in logs if e.get("habit_id") == hid and start <= e.get("date", "") <= end]
        days = _days(start, end) + 1 - sum(1 for e in mine if e.get("skipped"))
        return sum(1 for e in mine if e.get("completed") is True) / days if days >= least else None
    for hid in _input_habits(repo):
        now, before = rate(hid, _plus(today, -6), today, 4), rate(hid, _plus(today, -34), _plus(today, -7), 14)
        if now is not None and before and now < before / 2:
            return True
    return False


def held(repo, today):
    """This week's new offer waits because sleep fell apart. Never two reviews running:
    stamping a held one marks its ledger row (`web_write.py stamp-review`)."""
    row = next((r for r in _rows(repo, "data/review-ledger.ndjson") if r.get("id") == "not-moving"), {})
    return not row.get("held") and _inputs_low(repo, today)


def pick(repo, today):
    """This week's one item: a check that is due, else the first candidate, else None."""
    due = checks_due(repo, today)
    if due:
        r = due[0]
        return {"check": True, "id": r["id"], "title": r["feature"],
                "detail": f"You're trying this: {r['change'].rstrip('.')}. Since {focus_slots.short_date(r['date'])}. Did it work?"}
    found = candidates(repo, today)
    if found and held(repo, today):  # only the input itself may come up
        found = [c for c in found if c["item"] in {f"habit:{h}" for h in _input_habits(repo)}]
    if not found:
        return None
    c, words = found[0], _state(repo).get("words") or {}
    change = words["text"] if words.get("item") == c["item"] else c["change"]
    lead = "" if c["state"] in ("drop", "swap") else "Try this: "
    return {"check": False, "id": c["item"], "title": c["title"], "state": c["state"], "evidence": c["evidence"],
            "change": change, "detail": f"{c['evidence']} {lead}{change.rstrip('.')}."}


def sections(repo, today):
    """The form's sections: this week's item, then the slot whose focuses take turns."""
    out = []

    def add(title, options, rid, row_title, detail, hint=None):
        out.append({"title": title, "options": options, "hint": hint,
                    "rows": [{"id": rid, "title": row_title, "detail": detail}]})
    p = pick(repo, today)
    if p and p["check"]:
        add("Did this change work?", list(CHECK_STATUS), p["id"], p["title"], p["detail"])
    elif p:
        add("Not moving", OFFER_OPTIONS, p["id"], p["title"], p["detail"], "Not now: it comes back in 4 weeks.")
    focus = _rows(repo, FOCUS)
    now = focus_slots.turn_now(focus)
    turn = focus_slots.turn_due(focus, _rows(repo, PROJECTS), today)
    if turn and turn["now"]:
        add("Time to swap?", TURN_OPTIONS, TURN, f"{turn['now']['title']} → {turn['next']['title']}", turn["why"])
    elif turn:
        add("No focus is taking a turn", EMPTY_OPTIONS, TURN, f"Start {turn['next']['title']}?", turn["why"])
    if now and (now.get("slot_since") or "") < today:
        add("This turn", SESSION_OPTIONS, SESSIONS, "Sessions in the last 7 days", now["title"])
    return out


# ---------------------------------------------------------------- saving the answers
def _apply_sessions(repo, choice, today):
    now = focus_slots.turn_now(_rows(repo, FOCUS))
    if not now:
        return "SKIPPED sessions: nothing holds the slot"
    f = NdjsonFile(repo / CHECKINS)
    row = next((r for r in f.records if r["date"] == today and r["focus_id"] == now["id"]), None)
    if row:
        row["count"] = int(choice[0])
    else:
        f.records.append({"date": today, "focus_id": now["id"], "count": int(choice[0])})
    f.write()
    return f"{now['title']}: {choice} sessions"


def _apply_turn(repo, choice, today):
    focus, projects = NdjsonFile(repo / FOCUS), NdjsonFile(repo / PROJECTS)
    swapping = choice in (SWAP, START)
    if not focus_slots.turn_next(focus.records) and (swapping or not focus_slots.turn_now(focus.records)):
        return f"SKIPPED {choice}: no focus is resting"
    if swapping:
        old, new = focus_slots.swap(focus.records, projects.records, today)
        if projects.changed():
            projects.write()
        line = f"{new['title']} has the slot until {focus_slots.short_date(new['turn_ends'])}" + (f"; {old['title']} rests" if old else "")
    else:
        f = focus_slots.extend(focus.records, today)
        line = (f"{f['title']} stays until {focus_slots.short_date(f['turn_ends'])}" if f.get("turn_ends")
                else f"{f['title']}: asked again after {focus_slots.short_date(f['stayed_until'])}")
    focus.write()
    return line


def _apply_offer(rid, choice, note, c, shown, log, state, today):
    newest = next((r for r in reversed(log.records) if r.get("item") == rid), {})
    if newest.get("status") in ("trying", "dropped") and newest.get("date") == today:
        return f"{newest['feature']}: already saved today"
    if choice == TRY and not c:
        return f"SKIPPED {rid}: it is moving again or already being tried"
    if choice == TRY and c["state"] in ("drop", "swap") and not note:
        return f"SKIPPED {c['title']}: Try it needs a note saying what to use instead"
    # It may have left the list since the form was drawn: Not now and Drop it still count.
    c = c or {"title": rid, "state": "change", "change": "", "evidence": "Asked for in the review."}
    if choice == NOT_NOW:
        state.setdefault("snoozed", {})[rid] = _plus(today, SNOOZE_DAYS)
        return f"{c['title']}: not now, back in 4 weeks"
    prefix = f"ww-{today.replace('-', '')}-"
    row = {"id": f"{prefix}{1 + sum(1 for r in log.records if r['id'].startswith(prefix)):03d}", "date": today,
           "feature": c["title"], "item": rid}
    if choice == DROP:
        log.records.append({**row, "kind": "feature", "change": "Dropped", "why": c["evidence"], "status": "dropped",
                            "review_on": None, "outcome": note, "walkthrough": None})
        return f"DROP {rid}: {c['title']}"
    trial = c["state"] == "trial"
    change = note or (shown["change"] if shown and shown["id"] == rid else c["change"])
    row.update(kind="trial" if trial else "cadence", change=change, why=c["evidence"], status="trying",
               review_on=_plus(today, TRIAL_DAYS if trial else CHANGE_DAYS), outcome=None,
               walkthrough="pending" if trial else None)
    log.records.append(row)
    return f"{c['title']}: trying it, checked {focus_slots.short_date(row['review_on'])}"


def apply(repo, answers, today):
    """Save a filled form; one line per answer. A line starting `DROP` is left for the agent,
    because dropping means something different for each kind, and one starting `SKIPPED` was
    not saved and is told to the user."""
    repo = Path(repo)
    log, state, done = NdjsonFile(repo / WHAT_WORKS), _state(repo), []
    choices, notes = answers.get("choices") or {}, answers.get("notes") or {}
    by_item, shown = {c["item"]: c for c in candidates(repo, today)}, pick(repo, today)
    # The sessions first: they belong to the focus that held the slot before any swap.
    for rid, choice in sorted(choices.items(), key=lambda kv: kv[0] != SESSIONS):
        note = notes.get(rid)
        check = next((r for r in log.records if r["id"] == rid), None)
        if rid == SESSIONS and choice in SESSION_OPTIONS:
            done.append(_apply_sessions(repo, choice, today))
        elif rid == TURN and choice in TURN_OPTIONS + EMPTY_OPTIONS:
            done.append(_apply_turn(repo, choice, today))
        elif check and choice in CHECK_STATUS:
            check.update(status=CHECK_STATUS[choice], outcome=note or f"{choice} ({today})", walkthrough=None)
            done.append(f"{check['feature']}: {choice.lower()}")
        elif choice in OFFER_OPTIONS and rid.split(":")[0] in OFFERS["trial"]:
            done.append(_apply_offer(rid, choice, note, by_item.get(rid), shown, log, state, today))
        else:
            done.append(f"SKIPPED {rid}: {choice} does not fit any row")
    if log.changed():
        log.write()
    state["snoozed"] = {k: v for k, v in (state.get("snoozed") or {}).items() if v > today}
    if choices and (state["snoozed"] or (repo / STATE).exists()):
        state.pop("words", None)
        _save_state(repo, state)
    return done


def set_words(repo, item, text, today):
    """Your agent's change for this week's item, in place of the fixed sentence."""
    p = pick(repo, today)
    if not p or p["check"] or p["id"] != item or p["state"] in ("drop", "swap"):
        raise SystemExit(f"{item} is not this week's item, or it takes no new words.")
    _save_state(repo, {**_state(repo), "words": {"item": item, "text": " ".join(text.split())[:WORDS_MAX]}})


def pending_walkthrough(repo):
    return next((r for r in _rows(repo, WHAT_WORKS) if r.get("walkthrough") == "pending" and r.get("status") == "trying"), None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--today")
    ap.add_argument("--candidates", action="store_true")
    ap.add_argument("--apply", metavar="JSON")
    ap.add_argument("--words", nargs=2, metavar=("ITEM", "TEXT"))
    ap.add_argument("--walkthrough", action="store_true")
    ap.add_argument("--walked", metavar="WW_ID")
    a = ap.parse_args(argv)
    today = a.today or datetime.now(ZoneInfo(os.environ.get("LOCAL_TZ") or "America/Denver")).date().isoformat()
    if a.apply:
        print("\n".join(apply(REPO, json.loads(a.apply), today)))
    elif a.words:
        set_words(REPO, *a.words, today)
    elif a.walkthrough:
        r = pending_walkthrough(REPO)
        print(json.dumps(r, ensure_ascii=False) if r else "")
    elif a.walked:
        log = NdjsonFile(REPO / WHAT_WORKS)
        row = next((r for r in log.records if r["id"] == a.walked), None)
        if not row:
            raise SystemExit(f"no row {a.walked}")
        row["walkthrough"] = today
        log.write()
    else:
        print(json.dumps(candidates(REPO, today) if a.candidates else sections(REPO, today), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
