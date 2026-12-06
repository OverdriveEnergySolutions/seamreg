"""The primitives map: primitives.json, its check, and the line every answer about a linked seam carries."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from seams import check, cli

ROOT = Path(__file__).resolve().parents[1]


def seam(sid, paths=("app/a.py", "app/b.py")):
    return {"id": sid, "title": sid.title(), "kind": "vocabulary", "must_agree": "Same statuses.", "risk": "high",
            "consequence": "c", "copies": [{"path": p} for p in paths]}


def prim(pid="order-status", **extra):
    return {"id": pid, "name": "OrderStatus", "summary": "The order statuses.", "code": ["app/status.py"],
            "use": "from app.status import OrderStatus", "seams": ["statuses"], **extra}


def repo(tmp_path, prims=None, seams=None):
    (tmp_path / "app").mkdir()
    for f in ("a.py", "b.py", "status.py"):
        (tmp_path / "app" / f).write_text("x\n")
    (tmp_path / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": seams or [seam("statuses")]}))
    if prims is not None:
        (tmp_path / "primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": prims}))
    return tmp_path


def errors(root):
    return check.primitives_errors(root, check.load(root / "seams.json"))


def test_no_file_is_fine_and_a_good_file_passes(tmp_path, capsys):
    root = repo(tmp_path)
    assert errors(root) == []
    (root / "primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": [prim()]}))
    assert errors(root) == []
    assert check.main(["--root", str(root)]) == 0
    assert "1 primitives in primitives.json still exist" in capsys.readouterr().out


def test_a_folder_or_a_glob_is_a_home(tmp_path):
    root = repo(tmp_path, [prim(code=["app"]), prim("two", code=["app/**/*.py"], seams=[])])
    assert errors(root) == []


def test_the_check_names_each_problem(tmp_path, capsys):
    root = repo(tmp_path, [prim(code=["app/gone.py"], docs=["docs/x.md"]),
                           prim("order-status", seams=["statuses", "nope"])])
    found = "\n".join(errors(root))
    assert "code 'app/gone.py' does not exist" in found
    assert "docs 'docs/x.md' does not exist" in found
    assert "id used twice" in found
    assert "seam 'nope' is not in seams.json" in found
    assert "seam 'statuses' already belongs to primitive 'order-status'" in found
    assert check.main(["--root", str(root)]) == 1


def test_a_bad_file_fails_the_check_but_never_the_hook(tmp_path, capsys):
    root = repo(tmp_path)
    (root / "primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": [{"id": "x"}]}))
    assert check.main(["--root", str(root)]) == 1
    assert "primitives.json" in capsys.readouterr().out
    assert check.primitives_for(root) == {}
    (root / "primitives.json").write_text("{not json")
    assert check.primitives_for(root) == {}
    out = check.run_hook(json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(root / "app/a.py")}}),
                         root)
    assert "seam 'statuses'" in out["hookSpecificOutput"]["additionalContext"]


def test_the_edit_hook_names_the_primitive_and_warns_the_list_is_not_all(tmp_path):
    root = repo(tmp_path, [prim()])
    out = check.run_hook(json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(root / "app/a.py")}}),
                         root)
    text = out["hookSpecificOutput"]["additionalContext"]
    assert "primitive: OrderStatus (app/status.py)" in text
    assert "Use it: from app.status import OrderStatus." in text
    assert "may not be all of them" in text


def test_a_seam_no_primitive_names_reads_as_before(tmp_path):
    root = repo(tmp_path, [prim(seams=[])])
    data = check.load(root / "seams.json")
    s = data["seams"][0]
    assert check.describe(s, ["app/a.py"], ["app/b.py"], prims=check.primitives_for(root)) == \
        check.describe(s, ["app/a.py"], ["app/b.py"])


def test_about_changed_and_markdown_name_the_primitive(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    assert check.main(["--root", str(root), "--about", "statuses"]) == 0
    assert "primitive: OrderStatus" in capsys.readouterr().out
    check.main(["--root", str(root), "--changed", "app/a.py"])
    assert "primitive: OrderStatus" in capsys.readouterr().out
    check.main(["--root", str(root), "--changed", "app/a.py", "--markdown"])
    assert "Primitive: OrderStatus" in capsys.readouterr().out


def test_notes_carry_the_primitive_and_go_stale_when_it_changes(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    reg = json.loads((root / "seams.json").read_text())
    (root / "seams.json").write_text(json.dumps({**reg, "notes": ["rules", "claude-md"]}))
    assert check.main(["--root", str(root), "--notes"]) == 0
    assert "primitive: OrderStatus" in (root / ".claude/rules/seams/statuses.md").read_text()
    assert "Primitive: OrderStatus (`app/status.py`), reuse it." in (root / "CLAUDE.md").read_text()
    assert check.main(["--root", str(root)]) == 0
    (root / "primitives.json").write_text(json.dumps({"primitives_version": 1,
                                                      "primitives": [prim(name="Status")]}))
    assert check.main(["--root", str(root)]) == 1
    assert "out of date" in capsys.readouterr().out


def test_primitives_never_enter_the_registry_schema():
    # An older checker copy in a team's CI rejects any new field in seams.json (record 0004).
    assert "primitives" not in check.SCHEMA["properties"]
    assert "primitive" not in check.SCHEMA["properties"]["seams"]["items"]["properties"]


def test_committed_primitives_schema_matches_generated(capsys):
    committed = json.loads((ROOT / "schema/primitives.schema.json").read_text())
    assert committed == check.PRIMITIVES_SCHEMA, "run: seams schema --primitives --write schema/primitives.schema.json"
    assert cli.main(["schema", "--primitives"]) == 0
    assert json.loads(capsys.readouterr().out) == check.PRIMITIVES_SCHEMA


def test_copied_checker_reads_the_map_alone(tmp_path):
    # The copy in a team's repo runs with no package around it.
    script = tmp_path / "seams_check.py"
    script.write_text((ROOT / "src/seams/check.py").read_text())
    (tmp_path / "r").mkdir()
    root = repo(tmp_path / "r", [prim()])
    out = subprocess.run([sys.executable, str(script), "--root", str(root), "--changed", "app/a.py"],
                         capture_output=True, text=True)
    assert "primitive: OrderStatus" in out.stdout
