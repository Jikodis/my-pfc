"""Unit tests for review_forms: which review is up, and the form each one shows."""

import json

import pytest

from automations.scripts import pfc_writes, review_forms

TODAY = "2025-03-10"


def _nd(rows):
    return "".join(json.dumps(r) + "\n" for r in rows)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "6-tasks/_data").mkdir(parents=True)
    (tmp_path / "5-projects/_data").mkdir(parents=True)
    monkeypatch.setattr(review_forms, "REPO", tmp_path)
    return tmp_path


def _ledger(repo, rows):
    (repo / "data/review-ledger.ndjson").write_text(_nd(rows))


def _row(rid, last_done, cadence=7, **extra):
    return {"id": rid, "label": rid.title(), "tier": "weekly", "cadence_days": cadence, "mode": "sample",
            "last_done": last_done, **extra}


def _read(repo):
    return {r["id"]: r for r in map(json.loads, (repo / "data/review-ledger.ndjson").read_text().splitlines())}


@pytest.fixture
def writer(repo, monkeypatch):
    """review_forms' ledger writes, applied by the real pfc_writes functions."""
    calls = []

    def write(cmd):
        calls.append(cmd)
        rows = list(_read(repo).values())
        if cmd[0] == "stamp-review":
            pfc_writes.stamp_review(rows, cmd[1], TODAY)
        else:
            pfc_writes.mark_review_seen(rows, cmd[1], cmd[2:])
        _ledger(repo, rows)
    monkeypatch.setattr(review_forms, "_write", write)
    return calls


def _insights(repo, n):
    (repo / "data/insights.ndjson").write_text(_nd(
        [{"id": f"ins-{i}", "status": "active", "insight": f"Noticed {i}"} for i in range(n)]))


def _ids(review):
    return [r["id"] for s in review["sections"] if s["kind"] == "choices" for r in s["rows"]]


def test_nothing_due_is_none(repo):
    _insights(repo, 1)
    _ledger(repo, [_row("insights-review", "2025-03-09")])
    assert review_forms.current_review({}, TODAY) is None


def test_a_review_with_nothing_to_ask_is_skipped_and_auto_stamped(repo, writer):
    _insights(repo, 1)
    _ledger(repo, [_row("values-alignment", "2025-01-01"), _row("insights-review", "2025-02-20"),
                   _row("tasks-missing-area", "2025-01-01", mode="agent")])
    assert review_forms.current_review({}, TODAY)["id"] == "insights-review"
    assert review_forms.auto_stamp({}, TODAY, dry_run=True) == ["values-alignment"] and writer == []
    review_forms.auto_stamp({}, TODAY)
    assert _read(repo)["values-alignment"]["last_done"] == TODAY
    assert _read(repo)["tasks-missing-area"]["last_done"] == "2025-01-01"


def test_never_done_first_then_the_tiers_take_turns(repo):
    _ledger(repo, [
        _row("m-old", "2024-06-01", 30, tier="monthly"), _row("m-new", "2025-01-20", 30, tier="monthly"),
        _row("w-old", "2025-01-02"), _row("w-new", "2025-01-10"), _row("never", "2000-01-01", 30, tier="monthly")])
    assert [r["id"] for _, r in review_forms.due_reviews(TODAY)] == ["never", "w-old", "w-new", "m-old", "m-new"]


def test_a_sitting_is_three_rows_with_no_count_and_no_lateness(repo):
    _insights(repo, 20)
    _ledger(repo, [_row("insights-review", "2024-01-01")])
    review = review_forms.current_review({}, TODAY)
    assert _ids(review) == ["ins-0", "ins-1", "ins-2"]
    assert not {"due_count", "overdue_days"} & set(review) and "20" not in json.dumps(review)


def test_a_sample_is_stamped_after_one_sitting_and_the_round_starts_over(repo, writer):
    _insights(repo, 4)
    _ledger(repo, [_row("insights-review", "2025-01-01")])
    review_forms.finish("insights-review", ["ins-0", "ins-1", "ins-2"], {}, TODAY)
    row = _read(repo)["insights-review"]
    assert row["last_done"] == TODAY and row["seen"] == ["ins-0", "ins-1", "ins-2"]
    assert _ids(review_forms.current_review({}, TODAY, "insights-review")) == ["ins-3"]
    review_forms.finish("insights-review", ["ins-3"], {}, TODAY)
    assert "seen" not in _read(repo)["insights-review"]


def test_a_full_pass_stays_due_until_its_last_row_and_asks_its_prompt_last(repo, writer):
    home = {"focuses": {"pursuit": [{"focus_id": f"f{i}", "title": f"F{i}", "light": "red"} for i in range(4)]},
            "parked_focuses": [{"id": "f9", "title": "Resting", "label": "Parked"}]}
    _ledger(repo, [_row("focus-repick", "2024-10-01", 90, mode="full")])
    review = review_forms.current_review(home, TODAY)
    assert _ids(review) == ["f0", "f1", "f2"] and [s["kind"] for s in review["sections"]] == ["choices"]
    review_forms.finish("focus-repick", ["f0", "f1", "f2"], home, TODAY)
    assert _read(repo)["focus-repick"]["last_done"] == "2024-10-01"
    review = review_forms.current_review(home, TODAY)
    assert _ids(review) == ["f3", "f9"] and review["sections"][-1]["kind"] == "prompt"
    review_forms.finish("focus-repick", ["f3", "f9"], home, TODAY)
    row = _read(repo)["focus-repick"]
    assert row["last_done"] == TODAY and "seen" not in row


def test_not_moving_is_always_stamped_and_keeps_no_seen(repo, writer):
    _ledger(repo, [_row("not-moving", "2025-01-01")])
    review_forms.finish("not-moving", ["project:p1"], {}, TODAY)
    assert writer == [["stamp-review", "not-moving"]]


def test_an_agent_review_shows_only_as_its_flag(repo, writer):
    _insights(repo, 1)
    _ledger(repo, [_row("insights-review", "2024-01-01"), _row("usage-audit", "2025-01-01", mode="agent")])
    assert review_forms.current_review({}, TODAY)["id"] == "insights-review"
    assert review_forms.agent_due(TODAY) == ["usage-audit"]
    _ledger(repo, [_row("insights-review", "2024-01-01"),
                   _row("usage-audit", TODAY, mode="agent", flag="The inbox page went unused. Cut it?")])
    review = review_forms.current_review({}, TODAY)
    assert review["sections"][0]["options"] == ["Do it", "Not now"] and _ids(review) == ["flag"]
    review_forms.finish("usage-audit", ["flag"], {}, TODAY)
    assert "flag" not in _read(repo)["usage-audit"]


def test_flagged_hypotheses_show_their_rows(repo):
    (repo / "data/hypotheses.ndjson").write_text(_nd(
        [{"id": f"hyp-{i}", "status": "active", "hypothesis": f"H{i}", "last_reviewed": f"2025-01-0{9 - i}"} for i in range(1, 6)]))
    _ledger(repo, [_row("hypotheses-review", TODAY, mode="agent", flag="5 need your call.")])
    review = review_forms.current_review({}, TODAY)
    assert _ids(review) == ["hyp-5", "hyp-4", "hyp-3"] and review["intro"] == "5 need your call."


@pytest.mark.parametrize("big,day,first,last", [
    ("weekly", "2025-03-09", "2025-03-09", "2025-03-10"), ("weekly", "2025-03-15", "2025-03-09", "2025-03-10"),
    ("monthly", "2025-03-04", "2025-03-04", "2025-03-08"), ("monthly", "2025-03-03", "2025-02-04", "2025-02-08"),
    ("quarterly", "2025-03-10", "2025-01-09", "2025-01-15"), ("yearly", "2025-01-15", "2024-01-16", "2024-02-05")])
def test_windows(big, day, first, last):
    assert [d.isoformat() for d in review_forms.last_window(big, day)] == [first, last]


def _part(rid, big, n, last_done, **extra):
    return _row(rid, last_done, part_of=big, part=n, tier=big, **extra)


def test_a_big_review_leads_by_name_while_its_window_is_open(repo):
    _insights(repo, 1)
    _ledger(repo, [_row("insights-review", "2024-01-01"), _part("focus-repick", "quarterly", 1, "2025-01-10", mode="full"),
                   _part("strengths-refresh", "quarterly", 2, "2000-01-01")])
    review = review_forms.current_review({}, "2025-01-12")
    assert review["label"] == "Quarterly review, part 2 of 2: Strengths-Refresh"
    assert review["intro"] == "Open through Wednesday, January 15." and review["big"] == "quarterly"
    assert review_forms.current_review({}, "2025-01-16")["id"] == "insights-review"


def test_a_part_left_unanswered_is_missed_once_and_never_on_a_new_repo(repo):
    _ledger(repo, [_part("not-moving", "weekly", 1, "2025-03-02"), _part("life-wheel", "monthly", 1, "2000-01-01")])
    assert review_forms.missed_parts("2025-03-12") == [("not-moving", "2025-03-09")]
    _ledger(repo, [_part("not-moving", "weekly", 1, "2025-03-02", missed=["2025-03-09"])])
    assert review_forms.missed_parts("2025-03-12") == []


def test_a_habit_green_four_weeks_is_offered_its_next_step(repo):
    from datetime import date, timedelta
    (repo / "config").mkdir()
    (repo / "config/habit_schema.yaml").write_text(
        "daily_habits:\n  - {id: spanish, name: Spanish, frequency: 2, ramp: {starter: 1, target: 4}}\n"
        "  - {id: reading, name: Reading, frequency: 4, ramp: {starter: 1, target: 4}}\n")
    (repo / "7-habits/_data").mkdir(parents=True)
    days = [(date.fromisoformat(TODAY) - timedelta(days=i)).isoformat() for i in range(35)]
    (repo / "7-habits/_data/habits-daily.ndjson").write_text(_nd(
        [{"habit_id": h, "date": d, "completed": True} for d in days for h in ("spanish", "reading")]))
    ready = review_forms.build_form("habit-rate", {}, TODAY)[0]
    assert [(r["id"], r["detail"]) for r in ready["rows"]] == [
        ("spanish", "Green 4 weeks running: ready to go from 2 to 3 a week")]


def test_household_status_rows_come_from_the_home_dict(repo):
    _ledger(repo, [_row("household-status", "2025-01-01", cadence=30)])
    home = {"household": {"rows": [{"key": "kitchen", "label": "Kitchen", "light": "red", "note": "Dishes"},
                                   {"key": "garage", "label": "Garage", "light": "green", "note": None}]}}
    section = review_forms.current_review(home, TODAY)["sections"][0]
    assert section["options"] == ["Green", "Yellow", "Red"]
    assert [(r["id"], r["detail"]) for r in section["rows"]] == [("kitchen", "red: Dishes"), ("garage", "green")]
    assert review_forms.current_review({"household": None}, TODAY) is None  # parked


def test_findings_alignment_lists_active_findings_only(repo):
    _ledger(repo, [_row("findings-alignment", "2025-01-01", cadence=30)])
    (repo / "data/findings.ndjson").write_text(_nd([
        {"id": "finding-20250101-001", "status": "active", "finding": "Walks help sleep", "domain": "sleep"},
        {"id": "finding-20250101-002", "status": "superseded", "finding": "Old", "domain": "work"}]))
    assert _ids(review_forms.current_review({}, TODAY)) == ["finding-20250101-001"]


def test_every_ledger_id_in_the_template_has_a_form_and_an_apply_row():
    from pathlib import Path
    root = Path(review_forms.__file__).resolve().parents[2]
    ledger, skill = root / "data/review-ledger.ndjson", (root / ".agents/skills/pfc-review/SKILL.md").read_text()
    ids = [json.loads(line)["id"] for line in ledger.read_text().splitlines() if line.strip()]
    assert ids
    assert [i for i in ids if f"`{i}`" not in skill] == []
    generic = review_forms.build_form("no-such-review", {}, TODAY)
    # No ledger review falls through to the catch-all form.
    assert [i for i in ids if review_forms.build_form(i, {}, TODAY) == generic] == []


def test_life_wheel_without_items_or_snapshot_rates_the_area_folders(repo):
    _ledger(repo, [_row("life-wheel", "2025-01-01", cadence=30)])
    for name in ("career", "health", "_data"):
        (repo / "2-areas" / name).mkdir(parents=True, exist_ok=True)
    section = review_forms.current_review({"areas": {"rows": []}}, TODAY)["sections"][0]
    assert section["options"] == ["Green", "Yellow", "Red"]
    assert [r["id"] for r in section["rows"]] == ["career", "health"]


def test_household_without_a_snapshot_asks_for_the_rooms(repo):
    _ledger(repo, [_row("household-status", "2025-01-01", cadence=30)])
    section = review_forms.current_review({"household": {"rows": []}}, TODAY)["sections"][0]
    assert section["kind"] == "prompt" and section["id"] == "rooms"
