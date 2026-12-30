"""Archiving a card in the 🍽️ Pick from these list on Trello is "Not today"
(trello_writeback.sync_skipped_cards), and what the sync may commit (GitCommitter)."""

from __future__ import annotations

import json
import subprocess
from unittest.mock import patch

import pytest

from trello_writeback import GitCommitter, sync_skipped_cards

TODAY = "2025-11-10"
MENU = "🍽️ Pick from these"
API = {"id": "app", "authType": "appKeyToken"}


class FakeCommitter:
    def __init__(self, ready=True):
        self.is_ready, self.commits = ready, []

    def ready(self, path):
        return self.is_ready

    def commit(self, path, message):
        self.commits.append(message)


def _rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def board(tmp_path):
    """A repo with three open tasks on today's stored menu, task-b chosen, and a `skip`
    that runs the sync against a fake board."""
    data = tmp_path / "6-tasks/_data"
    data.mkdir(parents=True)
    focus, tasks = data / "daily-focus.ndjson", data / "tasks.ndjson"
    focus.write_text(json.dumps({"date": TODAY, "menu": ["task-a", "task-b"], "back": ["task-c"],
                                 "chosen": ["task-b"], "skipped": []}) + "\n")
    tasks.write_text("".join(json.dumps({"id": t, "status": "open", "description": t}) + "\n"
                             for t in ("task-a", "task-b", "task-c", "task-off")))

    class Board:
        focus_path, committer = focus, FakeCommitter()

        @staticmethod
        def archived(task, name="X", list_name=MENU, app=None, closed=True):
            return {"type": "updateCard", "appCreator": app,
                    "data": {"card": {"id": f"card-{task}", "name": name, "closed": closed},
                             "list": {"id": "L", "name": list_name}}}

        def skip(self, *actions, still_open=()):
            desc = lambda task: f"---\npfc-id: {task}\npfc-type: task\n---\n\nb"
            with patch("home_data.REPO", tmp_path), \
                    patch("trello_writeback.list_board_actions", return_value=list(actions)) as self.asked, \
                    patch("trello_writeback.list_lists", return_value=[{"id": "L", "name": MENU}]), \
                    patch("trello_writeback.list_cards_on_board",
                          return_value=[{"idList": "L", "desc": desc(t)} for t in still_open]), \
                    patch("trello_writeback.get_card",
                          side_effect=lambda k, t, cid, fields: {"id": cid, "desc": desc(cid.removeprefix("card-"))}):
                return sync_skipped_cards("K", "T", "B", today=TODAY, focus_path=focus, tasks_path=tasks,
                                          committer=self.committer)

    return Board()


def test_archiving_a_menu_card_skips_the_task_for_the_day(board):
    assert board.skip(board.archived("task-a"), board.archived("task-c")) == ["task-a", "task-c"]
    record = _rows(board.focus_path)[0]
    assert record["skipped"] == ["task-a", "task-c"] and record["menu"] == ["task-a", "task-b"]
    assert board.committer.commits == ["focus: skip task-a and 1 more (on Trello)"]
    # Only today's archives are asked for: local midnight, in UTC.
    assert board.asked.call_args.kwargs["since"].startswith("2025-11-10T07:00:00")


def test_archiving_an_on_it_card_takes_it_off_the_line(board):
    assert board.skip(board.archived("task-b", name="On it: task-b")) == ["task-b"]
    assert _rows(board.focus_path)[0]["chosen"] == []


@pytest.mark.parametrize("case", [
    {"app": API}, {"list_name": "✅ Tasks"}, {"closed": False}, {"task": "task-off"},
    {"task": "task-b"},  # archived before it was chosen, so the choice stands
])
def test_archives_that_are_not_a_skip(board, case):
    before = board.focus_path.read_text()
    assert board.skip(board.archived(**{"task": "task-a", **case})) == []
    assert board.focus_path.read_text() == before and board.committer.commits == []


def test_a_card_that_is_back_on_the_list_is_not_a_skip(board):
    assert board.skip(board.archived("task-a"), still_open=["task-a"]) == []


def test_nothing_is_written_when_the_file_cannot_be_committed(board):
    board.committer = FakeCommitter(ready=False)
    before = board.focus_path.read_text()
    assert board.skip(board.archived("task-a")) == [] and board.focus_path.read_text() == before


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)


def test_git_committer_is_ready_only_on_main_with_the_file_clean(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "T")
    f = tmp_path / "daily-focus.ndjson"
    f.write_text("{}\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "init")
    c = GitCommitter(tmp_path)
    assert c.ready(f) is True
    f.write_text('{"a":1}\n')
    assert c.ready(f) is False
    with patch("web_write.push", return_value=(True, None)):
        c.commit(f, "focus: skip x 2025-11-10")
    assert c.ready(f) is True
    assert _git(tmp_path, "log", "-1", "--format=%s").stdout.strip() == "focus: skip x 2025-11-10"
    _git(tmp_path, "checkout", "-q", "-b", "other")
    assert c.ready(f) is False
