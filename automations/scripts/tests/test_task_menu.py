"""task_menu: what is offered each day, what rests and what carries over."""
from task_menu import (back_label, build_menu, carried, is_resting, menu_done_days,
                       shown_dates, stored_menu, view)

DAY = "2025-01-15"


def task(tid, size="M", deadline=None, created="2025-01-01"):
    return {"id": tid, "size": size, "deadline": deadline, "created": created}


def record(day, menu=(), back=(), chosen=(), skipped=()):
    return {"date": day, "menu": list(menu), "back": list(back),
            "chosen": list(chosen), "skipped": list(skipped)}


def last_three_days(*ids):
    return [record(f"2025-01-{d}", menu=ids) for d in (12, 13, 14)]


def test_older_pick_records_count_as_shown():
    old = {"date": "2025-01-14", "critical": ["a", "b"], "bonus": "c"}
    assert shown_dates([old]) == {k: {"2025-01-14"} for k in "abc"}


def test_three_days_in_view_then_four_days_of_rest():
    shown = {"a": {"2025-01-01", "2025-01-02", "2025-01-03"}}
    resting = [d for d in range(1, 12) if is_resting("a", shown, f"2025-01-{d:02d}")]
    assert resting == [4, 5, 6, 7]


def test_a_resting_task_moves_to_the_back_rows():
    assert build_menu([task("a"), task("b")], last_three_days("a"), DAY) == {"menu": ["b"], "back": ["a"]}


def test_due_tasks_do_not_rest_until_a_week_overdue():
    due, week, stale = (task("due", deadline="2025-01-16"), task("week", deadline="2025-01-08"),
                        task("stale", deadline="2025-01-07"))
    menu = build_menu([due, week, stale], last_three_days("due", "week", "stale"), DAY)
    assert menu == {"menu": ["due", "week"], "back": ["stale"]}


def test_one_ranked_row_is_a_quick_task():
    many = [task(f"m{i}") for i in range(6)] + [task("quick", size="XS")]
    assert build_menu(many, [], DAY)["menu"] == ["m0", "m1", "m2", "m3", "quick"]


def test_the_quick_row_never_replaces_a_due_task():
    due = [task(f"d{i}", deadline=DAY) for i in range(5)]
    quick = task("quick", size="S")
    assert "quick" not in build_menu([*due, quick], [], DAY)["menu"]
    assert build_menu([*due[:4], task("m"), quick], [], DAY)["menu"][-1] == "quick"
    assert build_menu([*due[:4], task("old", deadline="2025-01-01"), quick], [], DAY)["menu"][-1] == "quick"


def test_back_rows_are_the_longest_unseen():
    records = [record("2024-11-01", ["old"]), record("2025-01-05", ["recent"])]
    ranked = [task(f"r{i}", size="S") for i in range(5)]
    rest = [task("recent"), task("old"), task("never")]
    assert build_menu(ranked + rest, records, DAY)["back"] == ["never", "old", "recent"]


def test_short_and_empty_lists():
    assert build_menu([task("a")], [], DAY) == {"menu": ["a"], "back": []}
    assert build_menu([], [], DAY) == {"menu": [], "back": []}


def test_an_unfinished_choice_carries_one_day_and_is_not_offered_again():
    records = [record("2025-01-14", ["a"], chosen=["a"])]
    assert carried(records, DAY) == ["a"]
    assert build_menu([task("a"), task("b")], records, DAY)["menu"] == ["b"]
    assert carried(records, "2025-01-16") == []


def test_view_splits_on_it_from_what_is_offered():
    records = [record("2025-01-14", chosen=["y"]),
               record(DAY, ["a", "b", "c"], ["d"], chosen=["b"], skipped=["c"])]
    ids = set("abcdy")
    assert view(stored_menu(records, DAY), records, DAY, ids, ids) == {
        "on_it": [{"id": "b", "from_yesterday": False}, {"id": "y", "from_yesterday": True}],
        "ranked": ["a"], "back": [{"id": "d", "last_shown": None}]}


def test_view_drops_finished_moved_and_skipped_tasks():
    records = [record("2025-01-14", chosen=["y"]),
               record(DAY, ["a", "gone"], ["moved"], chosen=["done"], skipped=["y"])]
    shown = view(stored_menu(records, DAY), records, DAY, {"a", "moved", "y"}, {"a"})
    assert shown == {"on_it": [], "ranked": ["a"], "back": []}


def test_a_day_without_a_saved_menu():
    assert stored_menu([{"date": DAY, "critical": ["a"]}], DAY) is None
    assert view(None, [], DAY, set(), set()) == {"on_it": [], "ranked": [], "back": []}


def test_back_label_names_the_year_only_when_it_differs():
    assert back_label(None, DAY) == "never shown before"
    assert back_label("2025-01-03", DAY) == "last shown Jan 3"
    assert back_label("2024-12-03", DAY) == "last shown Dec 3, 2024"


def test_menu_done_days_counts_only_days_that_had_a_menu():
    records = [{"date": "2025-01-13", "critical": ["x"]}, record("2025-01-14", ["a"], ["b"]),
               record(DAY, ["c"])]
    finished = {("x", "2025-01-13"), ("b", "2025-01-14"), ("c", "2025-01-16")}
    assert menu_done_days(records, finished, {"2025-01-13", "2025-01-14", DAY}) == (1, 2)
