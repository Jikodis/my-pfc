"""focus_slots: one pursuit per slot, and the slot whose focuses take turns."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import focus_slots as fs

TODAY = "2025-03-10"


def pursuit(fid, slot="takes_turns", **more):
    return {"id": fid, "tier": "pursuit", "title": fid.title(), "slot": slot, "parked": False, "retired_date": None, **more}


def three():
    """Guitar has the slot; drawing, then chess, wait."""
    return [pursuit("guitar", slot_since="2025-01-09", turn_ends="2025-03-09", projects=["p-guitar"]),
            pursuit("chess", parked=True, rests_until="2025-05-10"),
            pursuit("drawing", parked=True, rests_until="2025-03-10", projects=["p-draw"])]


def projects():
    return [{"id": "p-guitar", "active": True, "status": "active", "critical": True},
            {"id": "p-draw", "active": False, "status": "parked"}]


def by_id(rows):
    return {r["id"]: r for r in rows}


def test_a_slot_holds_one_live_pursuit_and_scheduled_has_no_limit():
    rows = [pursuit("a", "always_on"), pursuit("b", "always_on"), pursuit("c", "scheduled"), pursuit("d", "scheduled")]
    assert fs.overfull(rows) == ["Always on holds 1, has 2: A, B"]
    rows[1]["parked"] = True
    assert fs.overfull(rows) == []


def test_a_pursuit_without_a_slot_is_named_but_breaks_nothing():
    rows = [pursuit("a", None), pursuit("b", None, parked=True), {**pursuit("c", None), "tier": "foundation"}]
    assert fs.without_slot(rows) == ["A"] and fs.overfull(rows) == []


def test_slot_taken_by_names_the_one_in_it():
    rows = [pursuit("a", "always_on"), pursuit("b", "always_on", parked=True), pursuit("c", "scheduled")]
    assert fs.slot_taken_by(rows, rows[1])["id"] == "a"
    assert fs.slot_taken_by(rows, rows[0]) is None
    assert fs.slot_taken_by(rows, pursuit("d", "scheduled")) is None


def test_all_full_needs_every_limited_slot():
    rows = [pursuit(s, s) for s in ("always_on", "takes_turns", "small_moments")]
    assert fs.all_full(rows) and not fs.all_full(rows[:2])


def test_a_turn_is_due_after_its_last_day_or_when_its_work_is_done():
    assert fs.turn_due(three(), projects(), "2025-03-09") is None
    due = fs.turn_due(three(), projects(), TODAY)
    assert (due["now"]["id"], due["next"]["id"], due["why"]) == ("guitar", "drawing", "This turn ended Mar 9.")
    done = [{"id": "p-guitar", "status": "done"}]
    assert "nothing left" in fs.turn_due(three(), done, "2025-02-01")["why"]
    assert fs.turn_due(three()[:1], projects(), TODAY) is None  # nobody waits


def test_swap_moves_both_focuses_and_their_projects_and_lines_up_the_rest():
    rows, projs = three(), projects()
    old, new = fs.swap(rows, projs, TODAY)
    f, p = by_id(rows), by_id(projs)
    assert (old["id"], new["id"]) == ("guitar", "drawing")
    assert not f["drawing"]["parked"] and f["drawing"]["turn_ends"] == "2025-05-09" and f["drawing"]["slot_since"] == TODAY
    assert f["guitar"]["parked"] and f["guitar"]["turn_ends"] is None
    assert f["chess"]["rests_until"] == "2025-05-10" < f["guitar"]["rests_until"]
    assert p["p-draw"]["status"] == "active" and p["p-guitar"] == {"id": "p-guitar", "active": False, "status": "parked"}


def test_the_same_swap_twice_in_a_day_changes_nothing_more():
    rows, projs = three(), projects()
    fs.swap(rows, projs, TODAY)
    before = copy.deepcopy((rows, projs))
    old, new = fs.swap(rows, projs, TODAY)
    assert (rows, projs) == before and (old["id"], new["id"]) == ("chess", "drawing")


def test_a_finished_project_stays_done_through_a_swap():
    projs = [{"id": "p-guitar", "active": False, "status": "done"}]
    fs.swap(three(), projs, TODAY)
    assert projs[0]["status"] == "done"


def test_four_more_weeks_never_shortens_a_turn_and_stops_the_question():
    rows = three()
    fs.extend(rows, TODAY)
    f = by_id(rows)
    assert f["guitar"]["turn_ends"] == "2025-04-07" and f["drawing"]["rests_until"] == "2025-04-08"
    assert fs.turn_due(rows, projects(), "2025-04-07") is None and fs.turn_due(rows, projects(), "2025-04-08")
    rows[0]["turn_ends"] = "2025-06-01"
    assert fs.extend(rows, TODAY)["turn_ends"] == "2025-06-01"


def test_an_empty_slot_offers_the_one_waiting():
    rows = three()[1:]
    assert fs.turn_due(rows, [], TODAY)["now"] is None
    assert fs.extend(rows, TODAY)["id"] == "drawing"
    assert fs.turn_due(rows, [], TODAY) is None
    assert fs.swap(rows, [], TODAY)[0] is None and not by_id(rows)["drawing"]["parked"]


def test_nothing_to_swap_or_extend_is_an_error():
    with pytest.raises(ValueError):
        fs.swap(three()[:1], [], TODAY)
    with pytest.raises(ValueError):
        fs.extend([], TODAY)


def test_keep_alive_shows_on_sunday_only():
    assert fs.keep_alive(three(), "2025-03-09").startswith("Drawing is resting") and fs.keep_alive(three(), TODAY) is None


def test_rest_label():
    assert fs.rest_label({"rests_until": "2025-03-01"}) == "Resting until Mar 1" and fs.rest_label({}) == "Parked"
