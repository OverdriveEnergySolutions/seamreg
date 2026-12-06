"""The primitives map: seams.primitives.json, its check, and the line every answer about a linked seam carries."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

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
        (tmp_path / "seams.primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": prims}))
    return tmp_path


def errors(root):
    return check.primitives_errors(root, check.load(root / "seams.json"))


def test_no_file_is_fine_and_a_good_file_passes(tmp_path, capsys):
    root = repo(tmp_path)
    assert errors(root) == []
    (root / "seams.primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": [prim()]}))
    assert errors(root) == []
    assert check.main(["--root", str(root)]) == 0
    assert "1 primitives in seams.primitives.json still exist" in capsys.readouterr().out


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
    (root / "seams.primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": [{"id": "x"}]}))
    assert check.main(["--root", str(root)]) == 1
    assert "seams.primitives.json" in capsys.readouterr().out
    assert check.primitives_for(root) == {}
    (root / "seams.primitives.json").write_text("{not json")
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
    (root / "seams.primitives.json").write_text(json.dumps({"primitives_version": 1,
                                                      "primitives": [prim(name="Status")]}))
    assert check.main(["--root", str(root)]) == 1
    assert "out of date" in capsys.readouterr().out


def test_primitives_never_enter_the_registry_schema():
    # An older checker copy in a team's CI rejects any new field in seams.json (record 0004).
    assert "primitives" not in check.SCHEMA["properties"]
    assert "primitive" not in check.SCHEMA["properties"]["seams"]["items"]["properties"]


def test_committed_primitives_schema_matches_generated(capsys):
    committed = json.loads((ROOT / "schema/seams.primitives.schema.json").read_text())
    assert committed == check.PRIMITIVES_SCHEMA, "run: seams schema --primitives --write schema/seams.primitives.schema.json"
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


def test_a_broken_registry_gets_its_message_not_a_crash(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    no_id = {k: v for k, v in seam("statuses").items() if k != "id"}
    for bad in ({"schema_version": 1, "seams": [no_id]}, {"schema_version": 1, "seams": None},
                {"schema_version": 1, "seams": ["x"]}, []):
        (root / "seams.json").write_text(json.dumps(bad))
        assert check.main(["--root", str(root)]) == 1
        assert "seams.json" in capsys.readouterr().out
        assert check.main(["--root", str(root), "--notes"]) == 1


def test_a_broken_map_leaves_the_notes_alone(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    reg = json.loads((root / "seams.json").read_text())
    (root / "seams.json").write_text(json.dumps({**reg, "notes": "rules"}))
    assert check.main(["--root", str(root), "--notes"]) == 0
    note = root / ".claude/rules/seams/statuses.md"
    before = note.read_text()
    for text in (json.dumps({"primitives_version": 1, "primitives": [prim(owner="me")]}), "{not json",
                 json.dumps({"primitives_version": 1, "primitives": [prim(code=["app/gone.py"])]})):
        (root / "seams.primitives.json").write_text(text)
        assert check.main(["--root", str(root), "--notes"]) == 1
        assert "seams.primitives.json" in capsys.readouterr().out
        assert note.read_text() == before


def test_a_folder_only_a_cache_keeps_is_not_a_home(tmp_path):
    root = repo(tmp_path, [prim(code=["app/legacy"])])
    (root / "app/legacy/__pycache__").mkdir(parents=True)
    (root / "app/legacy/__pycache__/x.pyc").write_bytes(b"x")
    assert "is a folder with no files" in errors(root)[0]
    (root / "app/legacy/x.py").write_text("x\n")
    assert errors(root) == []


def test_mcp_check_and_get_know_the_map(tmp_path):
    root = repo(tmp_path, [prim()])
    assert check.mcp_call(root, "seams_check", {}).startswith("seams: ok")
    entry, line = check.mcp_call(root, "seams_get", {"id": "statuses"}).split("\n\n")
    assert json.loads(entry) == seam("statuses") and line.startswith("primitive: OrderStatus (app/status.py)")
    (root / "seams.primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": [prim(code=["app/gone.py"])]}))
    assert "app/gone.py" in check.mcp_call(root, "seams_check", {})


def test_apply_refuses_a_proposal_that_drops_a_linked_seam(tmp_path):
    from seams import merge
    root = repo(tmp_path, [prim()])
    before = (root / "seams.json").read_bytes()
    (root / "seams.proposed.json").write_text(json.dumps({"schema_version": 1, "seams": [seam("other")]}))
    _, found = merge.apply_proposal(root, root)
    assert "seam 'statuses' is not in seams.json" in found[0]
    assert (root / "seams.json").read_bytes() == before


def test_the_pr_comment_says_the_list_may_not_be_all(tmp_path, capsys):
    root = repo(tmp_path, [prim(name="Odd ` name")])
    check.main(["--root", str(root), "--changed", "app/a.py", "--markdown"])
    out = capsys.readouterr().out
    assert "The copies listed may not be all of them." in out
    assert "Primitive: Odd &#96; name (`app/status.py`)" in out


def test_notes_warn_when_the_copied_checker_is_another_version(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    cli.main(["init", "--root", str(root)])
    reg = json.loads((root / "seams.json").read_text())
    (root / "seams.json").write_text(json.dumps({**reg, "notes": "rules"}))
    capsys.readouterr()
    assert cli.main(["notes", "--root", str(root)]) == 0
    assert "warning" not in capsys.readouterr().err
    copy = root / "scripts/seams_check.py"
    copy.write_text(copy.read_text().replace(f'__version__ = "{check.__version__}"', '__version__ = "0.3.0"'))
    assert cli.main(["notes", "--root", str(root)]) == 0
    assert "seams init --upgrade" in capsys.readouterr().err


def test_a_verdict_packet_names_the_primitive(tmp_path):
    root = repo(tmp_path, [prim()], seams=[seam("statuses"), seam("other")])
    assert cli.main(["verdict", "--root", str(root)]) == 0
    text = (root / ".seams-scan/verdict/packets/vd-01.md").read_text()
    assert text.count("- Primitive: OrderStatus (`app/status.py`).") == 1


def test_schema_prints_one_schema_at_a_time():
    with pytest.raises(SystemExit):
        cli.main(["schema", "--settings", "--primitives"])


def test_a_repos_own_primitives_json_is_not_the_map(tmp_path):
    root = repo(tmp_path)
    (root / "primitives.json").write_text(json.dumps({"color": {"red": "#f00"}, "spacing": {"1": "4px"}}))
    assert check.main(["--root", str(root)]) == 0
