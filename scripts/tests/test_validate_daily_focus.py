"""validate.sh accepts a task menu and the older critical/bonus record in
daily-focus.ndjson, and rejects a malformed one or one that names an unknown task."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "validate.sh"
IDS = [f"task-20250101-{n:03d}" for n in range(1, 12)]


def lines(tmp_path: Path, *records: dict) -> str:
    """The daily-focus lines validate.sh prints for a repo that holds only these records."""
    (tmp_path / "scripts").mkdir(exist_ok=True)
    shutil.copy(SCRIPT, tmp_path / "scripts" / "validate.sh")
    data = tmp_path / "6-tasks" / "_data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "tasks.ndjson").write_text("".join(json.dumps({"id": i}) + "\n" for i in IDS))
    (data / "tasks-archive.ndjson").write_text("")
    (data / "daily-focus.ndjson").write_text("".join(json.dumps(r) + "\n" for r in records))
    out = subprocess.run(["bash", str(tmp_path / "scripts" / "validate.sh")], cwd=tmp_path,
                         capture_output=True, text=True)
    return "\n".join(l for l in (out.stdout + out.stderr).splitlines() if "daily-focus" in l)


def menu(**over) -> dict:
    return {"date": "2025-06-02", "menu": IDS[:5], "back": IDS[5:8], "chosen": [IDS[0]],
            "skipped": [IDS[1]], **over}


def test_both_shapes_may_share_the_file(tmp_path):
    old = {"date": "2025-06-01", "critical": [IDS[0]], "bonus": None, "completed": [IDS[0]]}
    out = lines(tmp_path, old, menu())
    assert "every record has a valid shape" in out and "all referenced task ids resolve" in out


@pytest.mark.parametrize("over", [
    {"menu": IDS[:6], "back": []}, {"back": IDS[5:9]}, {"back": [IDS[0]]}, {"menu": IDS[0]},
    {"chosen": [7]}, {"skipped": [IDS[0]]},
])
def test_a_malformed_menu_fails(tmp_path, over):
    assert "2025-06-02 has a wrong shape" in lines(tmp_path, menu(**over))


def test_a_record_with_neither_shape_fails(tmp_path):
    assert "has a wrong shape" in lines(tmp_path, {"date": "2025-06-02"})


@pytest.mark.parametrize("field", ["back", "chosen", "skipped"])
def test_an_unknown_id_fails(tmp_path, field):
    assert "unknown task id: task-20250101-999" in lines(tmp_path, menu(**{field: ["task-20250101-999"]}))
