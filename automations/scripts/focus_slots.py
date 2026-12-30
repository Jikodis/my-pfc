#!/usr/bin/env python3
"""Pursuit slots, and the slot whose focuses take turns.

A live pursuit holds one slot; `config/focus.yaml` says how many each slot holds (null is
no limit). One slot (`turns.slot`) is shared: several interests wait for it and one is on
at a time. The one on has `turn_ends`. A waiting one is `parked: true` with `rests_until`
(the day its turn may start), so every rule that leaves parked focuses out leaves it out
too. A turn never ends by itself: the weekly "Not moving" review asks (not_moving.py), and
`swap` or `extend` runs on the answer. A focus's projects rest with it.

    python3 automations/scripts/focus_slots.py    # the slots as JSON; exit 1 when one is overfull
"""
import json
from datetime import date, timedelta
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
_CFG = yaml.safe_load((REPO / "config/focus.yaml").read_text())
SLOTS = _CFG["tiers"]["pursuit"].get("slots") or {}
SLOT_LABELS = _CFG["tiers"]["pursuit"].get("slot_labels") or {}
_TURNS = _CFG.get("turns") or {}
TURN_SLOT = _TURNS.get("slot")
TURN_DAYS = _TURNS.get("days", 61)
EXTEND_DAYS = _TURNS.get("extend_days", 28)
SUNDAY = 6


def slot_label(slot):
    return SLOT_LABELS.get(slot) or (slot or "").replace("_", " ").capitalize()


def is_live(f):
    return f.get("tier") == "pursuit" and not f.get("retired_date") and not f.get("parked")


def is_resting(f):
    return bool(f.get("parked") and f.get("rests_until") and not f.get("retired_date"))


def _holding(focus, slot):
    return [f for f in focus if is_live(f) and f.get("slot") == slot]


def overfull(focus):
    """One sentence per slot holding more than its limit."""
    out = []
    for slot, limit in SLOTS.items():
        mine = _holding(focus, slot)
        if limit is not None and len(mine) > limit:
            out.append(f"{slot_label(slot)} holds {limit}, has {len(mine)}: {', '.join(f.get('title') or '' for f in mine)}")
    return out


def without_slot(focus):
    """Titles of live pursuits with no known slot."""
    return [f.get("title") or "" for f in focus if is_live(f) and f.get("slot") not in SLOTS]


def slot_taken_by(focus, record):
    """The live focus in the slot `record` would need, or None when there is room."""
    limit = SLOTS.get(record.get("slot"))
    if record.get("tier") != "pursuit" or limit is None:
        return None
    mine = [f for f in _holding(focus, record["slot"]) if f.get("id") != record.get("id")]
    return mine[0] if len(mine) >= limit else None


def all_full(rows):
    """Every slot with a limit is full (`rows`: anything with tier, parked and slot)."""
    limited = {s: n for s, n in SLOTS.items() if n is not None}
    return bool(limited) and all(len(_holding(rows, s)) >= n for s, n in limited.items())


def short_date(day):
    d = date.fromisoformat(day)
    return f"{d:%b} {d.day}"


def rest_label(f):
    """`Resting until Mar 1`, or `Parked` for a focus parked with no turn coming."""
    return f"Resting until {short_date(f['rests_until'])}" if f.get("rests_until") else "Parked"


def _waiting(focus):
    return sorted((f for f in focus if is_resting(f) and f.get("slot") == TURN_SLOT), key=lambda f: f["rests_until"])


def turn_now(focus):
    """The live focus in the shared slot."""
    return next(iter(_holding(focus, TURN_SLOT)), None) if TURN_SLOT else None


def turn_next(focus):
    """The resting focus whose turn comes first."""
    return next(iter(_waiting(focus)), None)


def turn_due(focus, projects, today):
    """{"now", "next", "why"} when the turn is over, or its projects are all finished, and
    another focus waits; also when nothing holds the slot ("now" is None). None otherwise,
    and while a "4 more weeks" answer runs."""
    now, nxt = turn_now(focus), turn_next(focus)
    if not nxt or today <= ((now or nxt).get("stayed_until") or ""):
        return None
    if not now:
        return {"now": None, "next": nxt, "why": "Nothing holds this slot now."}
    mine = [p for p in projects if p.get("id") in (now.get("projects") or [])]
    if mine and all(p.get("status") == "done" for p in mine):
        return {"now": now, "next": nxt, "why": f"{now['title']} has nothing left to finish."}
    if now.get("turn_ends") and today > now["turn_ends"]:
        return {"now": now, "next": nxt, "why": f"This turn ended {short_date(now['turn_ends'])}."}
    return None


def _set_projects(projects, ids, active):
    for p in projects:
        if p.get("id") in (ids or []) and p.get("status") not in ("done", "dropped"):
            p["active"], p["status"] = active, "active" if active else "parked"
            if not active:
                p.pop("critical", None)  # only an active project may carry it


def _line_up(waiting, day):
    """The waiting ones start one after another from the day after `day`, a full turn each."""
    start = date.fromisoformat(day) + timedelta(days=1)
    for f in waiting:
        f["rests_until"] = start.isoformat()
        start += timedelta(days=TURN_DAYS)


def start_turn(record, projects, today):
    """Give a focus the shared slot for a full turn, its projects with it."""
    record.update({"parked": False, "rests_until": None, "slot_since": today,
                   "turn_ends": (date.fromisoformat(today) + timedelta(days=TURN_DAYS - 1)).isoformat()})
    record.pop("stayed_until", None)
    _set_projects(projects, record.get("projects"), True)


def swap(focus, projects, today):
    """Rest the focus on now (if any) behind the others and start the next one; changes the
    records in place and returns (old, new). The same answer applied twice in a day changes
    nothing the second time."""
    now, nxt = turn_now(focus), turn_next(focus)
    if now and nxt and now.get("slot_since") == today:
        return nxt, now
    if not nxt:
        raise ValueError("No resting focus to swap to.")
    start_turn(nxt, projects, today)
    _line_up(_waiting(focus) + ([now] if now else []), nxt["turn_ends"])
    if now:
        now.update({"parked": True, "turn_ends": None})
        now.pop("stayed_until", None)
        _set_projects(projects, now.get("projects"), False)
    return now, nxt


def extend(focus, today):
    """EXTEND_DAYS more for the focus on now, never fewer than its turn has left; the
    waiting ones wait as long. With the slot empty, only the question waits."""
    now, nxt = turn_now(focus), turn_next(focus)
    if not (now or nxt):
        raise ValueError("No focus is on or resting in this slot.")
    later = (date.fromisoformat(today) + timedelta(days=EXTEND_DAYS)).isoformat()
    (now or nxt)["stayed_until"] = later
    if not now:
        return nxt
    now["turn_ends"] = max(later, now.get("turn_ends") or "")
    _line_up(_waiting(focus), now["turn_ends"])
    return now


def keep_alive(focus, today):
    """One Sunday line for the resting focus so the skill does not fade; None otherwise."""
    f = turn_next(focus)
    if not f or date.fromisoformat(today).weekday() != SUNDAY:
        return None
    return f"{f['title']} is resting: 10 minutes of something you already know. Nothing to log."


def main():
    path = REPO / "4-focus/_data/focus.ndjson"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
    print(json.dumps({"slots": {s: [f["title"] for f in _holding(rows, s)] for s in SLOTS},
                      "resting": {f["title"]: f["rests_until"] for f in rows if is_resting(f)},
                      "no_slot": without_slot(rows), "problems": overfull(rows)}, ensure_ascii=False, indent=1))
    return 1 if overfull(rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
