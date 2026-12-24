"""The primitives map: seams.primitives.json, its check, and the line every answer about a linked seam carries."""
from __future__ import annotations

import json
import os
import shutil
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
    assert "seam 'statuses' already belongs to primitive 'order-status'" in found  # two entries, one id
    assert check.main(["--root", str(root)]) == 1


def test_a_seam_listed_twice_in_one_primitive_says_so(tmp_path):
    root = repo(tmp_path, [prim(seams=["statuses", "statuses"])])
    found = "\n".join(errors(root))
    assert "seam 'statuses' is listed twice" in found and "already belongs" not in found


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


def git_repo(root):
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


def set_notes(root, notes):
    reg = json.loads((root / "seams.json").read_text())
    (root / "seams.json").write_text(json.dumps({**reg, "notes": notes}))


def test_odd_entries_in_the_map_are_problems_not_crashes(tmp_path, capsys):
    root = repo(tmp_path)
    (root / "web/x").mkdir(parents=True)
    (root / "web/x/page.tsx").write_text("x\n")  # so the bad class is compared with a name
    for text, said in ((json.dumps({"primitives_version": 1, "primitives": [prim(code=["web/[user-id]/*.tsx"])]}), "matches no file"),
                       (json.dumps({"primitives_version": 1, "primitives": [prim(code=["n" * 300])]}), "does not exist"),
                       ("[" * 100000 + "]" * 100000, "seams.primitives.json")):
        (root / "seams.primitives.json").write_text(text)
        assert check.main(["--root", str(root)]) == 1
        assert said in capsys.readouterr().out


def test_a_folder_of_links_into_the_repo_is_a_home(tmp_path):
    root = repo(tmp_path, [prim(code=["links"])])
    (root / "links").mkdir()
    (root / "links/app").symlink_to("../app")
    assert errors(root) == []
    (root / "links/app").unlink()
    (root / "links/out").symlink_to(tmp_path.parent)
    assert "is a folder with no files" in errors(root)[0]


def test_a_folder_the_check_skips_is_not_a_home(tmp_path):
    root = repo(tmp_path, [prim(code=["node_modules/@acme/ui"])])
    (root / "node_modules/@acme/ui").mkdir(parents=True)
    (root / "node_modules/@acme/ui/x.js").write_text("x\n")
    assert "a folder the check never reads" in errors(root)[0]


def test_another_worktree_inside_this_one_is_left_alone(tmp_path, capsys):
    root = git_repo(repo(tmp_path))
    set_notes(root, "claude-md")
    assert check.main(["--root", str(root), "--notes"]) == 0
    run = lambda *a: subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                                    capture_output=True)
    run("add", "-A")
    run("commit", "-qm", "x")
    run("worktree", "add", "-q", ".claude/worktrees/feat")
    other = root / ".claude/worktrees/feat/CLAUDE.md"
    before = other.read_text()
    assert check.BLOCK_START in before
    assert check.main(["--root", str(root)]) == 0
    assert check.main(["--root", str(root), "--notes"]) == 0
    assert other.read_text() == before
    assert not [f for f in check.Repo(root).files() if "worktrees" in f]
    assert "app/a.py" in check.Repo(root / ".claude/worktrees/feat").files()  # it is a fine root itself


def test_a_claude_md_git_ignores_gets_no_block_and_no_complaint(tmp_path):
    root = git_repo(repo(tmp_path))
    set_notes(root, "claude-md")
    (root / ".gitignore").write_text("app/CLAUDE.md\n")
    (root / "app/CLAUDE.md").write_text("mine\n")
    assert check.main(["--root", str(root), "--notes"]) == 0
    assert (root / "app/CLAUDE.md").read_text() == "mine\n"
    assert check.BLOCK_START in (root / "CLAUDE.md").read_text()
    (root / "app/CLAUDE.md").unlink()  # a clone does not have it
    assert check.main(["--root", str(root)]) == 0


def test_ignored_notes_are_checked_as_on_main(tmp_path, capsys):
    root = git_repo(repo(tmp_path))
    (root / ".gitignore").write_text(".claude\n")
    set_notes(root, "rules")
    assert check.main(["--root", str(root), "--notes"]) == 0
    set_notes(root, "cursor")  # a pull changed the mode, and the old notes are still on disk
    (root / ".cursor/rules/seams").mkdir(parents=True)
    found = check.all_errors(check.load(root / "seams.json"), root)
    # The old notes count until --notes removes them: only a mode still in use is left out, as on main.
    assert [e.split(":")[0] for e in found] == [".claude/rules/seams/statuses.md", ".cursor/rules/seams/statuses.mdc"]
    (root / "elsewhere").mkdir()
    shutil.rmtree(root / ".claude")
    (root / ".claude").symlink_to("elsewhere")
    set_notes(root, "rules")
    shutil.rmtree(root / ".cursor")
    found = check.all_errors(check.load(root / "seams.json"), root)
    assert len(found) == 1 and "goes through a link at '.claude'" in found[0]  # the writer's own errors stay


def test_text_utf8_cannot_hold_never_empties_a_file(tmp_path, capsys):
    root = repo(tmp_path, [prim(name="Order status \ud83d")])
    set_notes(root, "claude-md")
    (root / "CLAUDE.md").write_text("My own text.\n")
    assert check.main(["--root", str(root), "--notes"]) == 1
    assert "UTF-8 cannot save" in capsys.readouterr().out
    assert (root / "CLAUDE.md").read_text() == "My own text.\n"


def test_a_console_without_the_character_never_blocks_a_commit(tmp_path):
    root = repo(tmp_path, [prim(use="app \u2192 status")])
    out = subprocess.run([sys.executable, check.__file__, "--root", str(root), "--changed", "app/a.py"], capture_output=True,
                         env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert out.returncode == 0 and b"app \\u2192 status" in out.stdout


def test_another_registry_is_not_held_to_the_maps_seams(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    (root / "other.json").write_text(json.dumps({"schema_version": 1, "seams": [seam("other")]}))
    assert check.main(["--root", str(root), "--registry", str(root / "other.json")]) == 0
    assert check.main(["--root", str(root), "--registry", str(root / "seams.json")]) == 0
    (root / "seams.json").write_text((root / "other.json").read_text())
    assert check.main(["--root", str(root), "--registry", str(root / "seams.json")]) == 1


def test_notes_find_the_copy_wherever_init_put_it(tmp_path, capsys, monkeypatch):
    root = repo(tmp_path, [prim()])
    cli.main(["init", "--root", str(root), "--checker", "tools/check_seams.py"])
    set_notes(root, "rules")
    copy = root / "tools/check_seams.py"
    current = copy.read_text()
    capsys.readouterr()
    cli.main(["notes", "--root", str(root)])
    assert "warning" not in capsys.readouterr().err
    copy.write_text(current.replace(f'__version__ = "{check.__version__}"', '__version__ = "0.3.0"'))
    cli.main(["notes", "--root", str(root)])
    err = capsys.readouterr().err
    assert "--checker tools/check_seams.py" in err
    # The command it prints works from the folder it was run in, not only from the root.
    import re
    import shlex
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    command = shlex.split(re.search(r"`(seams init [^`]+)`", err).group(1))
    assert cli.main(command[1:]) == 0
    assert copy.read_text() == current and not any(elsewhere.iterdir())


def test_a_newer_copy_is_never_replaced_by_an_older_one(tmp_path, capsys):
    root = repo(tmp_path, [prim()])
    cli.main(["init", "--root", str(root)])
    set_notes(root, "rules")
    copy = root / "scripts/seams_check.py"
    newer = copy.read_text().replace(f'__version__ = "{check.__version__}"', '__version__ = "0.10.0"')
    copy.write_text(newer)
    capsys.readouterr()
    cli.main(["notes", "--root", str(root)])
    err = capsys.readouterr().err
    assert "Update the seams tool" in err and "--upgrade" not in err
    assert cli.main(["init", "--root", str(root), "--upgrade"]) == 1
    assert copy.read_text() == newer


def test_a_verdict_run_stops_on_a_broken_map(tmp_path, capsys):
    root = repo(tmp_path, [prim(), prim("two", seams=[], usage="x")])
    assert cli.main(["verdict", "--root", str(root)]) == 2
    assert "unknown field 'usage'" in capsys.readouterr().err
    assert not (root / ".seams-scan").exists()


# From the review of phase 2.

def test_a_submodule_stays_in_the_check_and_a_worktree_does_not(tmp_path):
    # As git lays them out (checked with real git): only a linked worktree's git folder holds `commondir`.
    root = tmp_path / "repo"
    for folder, text in (("lib", "gitdir: ../.git/worktrees/wt/modules/lib\n"),  # a submodule, in a repo that is a worktree
                         ("vendor/worktrees/lib", "gitdir: ../../../.git/modules/vendor/worktrees/lib\n"),
                         ("wt", f"gitdir: {root}/.git/worktrees/wt\n")):  # another worktree
        (root / folder).mkdir(parents=True)
        (root / folder / "x.py").write_text("x\n")
        (root / folder / ".git").write_text(text)
    (root / ".git/worktrees/wt/modules/lib").mkdir(parents=True)
    (root / ".git/worktrees/wt/commondir").write_text("../..\n")
    r = check.Repo(root)
    assert {"lib/x.py", "vendor/worktrees/lib/x.py"} <= set(r.files()) and "wt/x.py" not in r.files()
    assert r.resolve("lib/*.py")[1] is None
    assert r.holds_a_file("lib") and not r.holds_a_file("wt") and not r.holds_a_file("wt/sub")


@pytest.mark.parametrize("segs, match", [(["app", "[user-id]", "page.tsx"], True), (["app", "u", "page.tsx"], False),
                                         (["app", "d", "page.tsx"], False)])
def test_a_class_that_runs_backward_is_a_name_on_every_python(segs, match):
    assert check._glob_match(["app", "[user-id]", "*"], segs) is match


def test_a_class_that_runs_forward_is_still_a_class():
    assert check._glob_match(["app", "[a-c]", "*"], ["app", "b", "page.tsx"])
    assert check._glob_match(["app", "[!a-c]", "*"], ["app", "d", "page.tsx"])


def test_the_map_is_left_out_for_a_registry_that_is_not_the_roots(tmp_path, capsys):
    from seams import verdict
    root = repo(tmp_path, [prim()])
    (root / "other.json").write_text((root / "seams.json").read_text())
    for reg, named in ((root / "seams.json", True), (root / "other.json", False)):
        assert check.main(["--root", str(root), "--registry", str(reg), "--about", "statuses"]) == 0
        assert ("OrderStatus" in capsys.readouterr().out) is named
        assert check.main(["--root", str(root), "--registry", str(reg), "--changed", "app/a.py"]) in (0, 1)
        assert ("OrderStatus" in capsys.readouterr().out) is named
        paths, _ = verdict.write_packets(reg, root, tmp_path / ("out-" + reg.stem), 10)
        assert ("OrderStatus" in "".join(p.read_text() for p in paths)) is named
    set_notes(root, "claude-md")
    data = json.loads((root / "seams.json").read_text())
    for links, named in ((True, True), (False, False)):
        want, _, _ = check.plan_notes(data, root, links=links)
        assert want and any("OrderStatus" in (t or "") for t in want.values()) is named
    (root / "other.json").write_text(json.dumps(data))
    for reg, named in ((root / "other.json", False), (root / "seams.json", True)):
        assert check.main(["--root", str(root), "--registry", str(reg), "--notes"]) == 0, capsys.readouterr().out
        assert ("OrderStatus" in "".join(f.read_text() for f in root.rglob("CLAUDE.md"))) is named
        # The plain check plans the notes the same way, so it does not call the notes it just wrote out of date.
        assert check.main(["--root", str(root), "--registry", str(reg)]) == 0, capsys.readouterr().out


def test_a_path_git_refuses_does_not_hide_the_ignored_ones(tmp_path):
    root = git_repo(tmp_path / "repo")
    (root / ".gitignore").write_text("local.md\n")
    (root / "local.md").write_text("mine\n")
    # git stops the whole run at a path it cannot judge, such as one in a submodule or outside the repo.
    assert check._ignored_among(root, ["../outside.md", "local.md"]) == {"local.md"}
    assert check._ignored_among(root, ["local.md", "../outside.md"]) == {"local.md"}


def test_the_name_of_the_checker_never_raises_and_finds_a_moved_copy(tmp_path, monkeypatch):
    root = repo(tmp_path)
    body = Path(check.__file__).read_text()
    monkeypatch.setattr(check, "__file__", "/usr/lib/python3/site-packages/seams/check.py")
    assert check._me(root) == "scripts/seams_check.py"  # no copy anywhere: the usual place
    (root / "tools").mkdir()
    (root / "tools/x.py").write_text(body)
    assert check._me(root) == "tools/x.py"

    def boom(*a):
        raise RuntimeError("Symlink loop")
    monkeypatch.setattr(check, "relative", boom)
    assert check._me(root) == "scripts/seams_check.py"


def test_a_backtick_in_a_path_gets_a_longer_fence_in_the_block():
    s = seam("statuses", paths=("lib/`odd`.py", "app/b.py"))
    block = check._block([("app/b.py", s)], {"statuses": prim(code=["lib/`odd`.py"])})
    assert block.count("``lib/`odd`.py``") == 2  # elsewhere, and the primitive


def test_init_names_a_checker_path_it_cannot_read_as_a_checker(tmp_path, capsys):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/x.py").write_bytes("caf\xe9 = 1\n".encode("latin-1"))
    assert cli.main(["init", "--root", str(tmp_path), "--checker", "tools/x.py"]) == 1
    assert "is not checker" in capsys.readouterr().err
    (tmp_path / "tools/dir.py").mkdir()
    assert cli.main(["init", "--root", str(tmp_path), "--checker", "tools/dir.py"]) == 2
    assert "is a folder, not a file" in capsys.readouterr().err



def test_the_checker_is_looked_for_once_however_many_notes_are_stale(tmp_path, monkeypatch):
    root = repo(tmp_path, seams=[seam(f"s{i}") for i in range(4)])
    set_notes(root, "rules")
    calls = []
    real = check.find_copy
    monkeypatch.setattr(check, "find_copy", lambda r: calls.append(1) or real(r))
    monkeypatch.setattr(check, "__file__", "/usr/lib/python3/site-packages/seams/check.py")
    errors = check.all_errors(check.load(root / "seams.json"), root)
    assert sum("the note is missing" in e for e in errors) == 4 and calls == [1]



# From /code-review max 14.

def _git(root, *a):
    import subprocess
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)


def test_md_text_and_path_keep_a_line_break_from_ending_the_code_span():
    for out in (check._md_text("see `a\n\n@octocat <b>x</b>\n\nb` end"), check._md_path("a\n\n@octocat <b>x</b>\n\nb"),
                check._md_text("x\r\n# heading")):
        assert "\n" not in out and "\r" not in out


def test_the_block_names_the_primitive_as_it_is(tmp_path):
    root = repo(tmp_path, [prim(name="@acme/ui & <Status>\nlist")])
    set_notes(root, "claude-md")
    assert check.main(["--root", str(root), "--notes"]) == 0
    assert "Primitive: @acme/ui & <Status> list (" in (root / "CLAUDE.md").read_text()


def test_a_block_whose_home_git_ignores_is_named_in_a_warning(tmp_path, capsys):
    if not shutil.which("git"):
        pytest.skip("needs git")
    root = repo(tmp_path, [prim()])
    set_notes(root, "claude-md")
    _git(root, "init", "-q")
    (root / ".gitignore").write_text("CLAUDE.md\n")
    (root / "CLAUDE.md").write_text("Mine.\n")
    capsys.readouterr()
    assert check.main(["--root", str(root), "--notes"]) == 0
    assert "CLAUDE.md is ignored by git, so its seams block stays on this machine" in capsys.readouterr().err


def test_a_wider_rule_on_this_machine_does_not_fail_an_ignored_note(tmp_path, capsys):
    if not shutil.which("git"):
        pytest.skip("needs git")
    root = repo(tmp_path, [prim()])
    set_notes(root, "rules")
    _git(root, "init", "-q")
    (root / ".gitignore").write_text(".claude/rules/\n")  # CI leaves the notes out
    with open(root / ".git/info/exclude", "a") as fh:
        fh.write(".claude/\n")  # and git names only this rule here
    assert check.main(["--root", str(root)]) == 0, capsys.readouterr().out


@pytest.mark.parametrize("rules", [".git/info/exclude", ".gitignore"])
def test_an_ignored_block_is_still_checked(tmp_path, capsys, rules):
    if not shutil.which("git"):
        pytest.skip("needs git")
    root = repo(tmp_path, [prim()])
    set_notes(root, "claude-md")
    _git(root, "init", "-q")
    with open(root / rules, "a") as fh:
        fh.write("CLAUDE.md\n")
    assert check.main(["--root", str(root)]) == 1
    assert "CLAUDE.md: the note is missing" in capsys.readouterr().out
    assert check.main(["--root", str(root), "--notes"]) == 0
    (root / "CLAUDE.md").write_text((root / "CLAUDE.md").read_text().replace("reuse it", "use it"))
    assert check.main(["--root", str(root)]) == 1
    assert "CLAUDE.md: the note is out of date" in capsys.readouterr().out


def test_only_an_ignored_folder_leaves_per_seam_notes_out(tmp_path, capsys):
    if not shutil.which("git"):
        pytest.skip("needs git")
    root = repo(tmp_path, [prim()])
    set_notes(root, "rules")
    _git(root, "init", "-q")
    exclude = root / ".git/info/exclude"
    exclude.write_text("statuses*\n")  # one note, not the folder: a clone still calls it missing
    assert check.main(["--root", str(root)]) == 1
    assert "statuses.md: the note is missing" in capsys.readouterr().out
    exclude.write_text(".claude/\n")
    assert check.main(["--root", str(root)]) == 0
    note = root / ".claude/rules/seams/statuses.md"
    note.parent.mkdir(parents=True)
    note.write_text("Written by hand.\n")  # the writer cannot use this path, ignored or not
    assert check.main(["--root", str(root)]) == 1
    assert "was not written by seams" in capsys.readouterr().out


def test_a_junction_is_walked_as_a_link(tmp_path, monkeypatch):
    # os.path.islink is False for a Windows junction, and its lstat says reparse point. The real thing is
    # checked on Windows by hand; here the two halves are faked one at a time.
    import stat
    import types
    real_lstat = os.lstat
    fake = types.SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    monkeypatch.setattr(check.os, "lstat", lambda p, *a, **k: fake if str(p).endswith("junction") else real_lstat(p, *a, **k))
    assert check._is_link(str(tmp_path / "junction")) and not check._is_link(str(tmp_path))
    monkeypatch.setattr(check.os, "lstat", real_lstat)
    # The walk asks _is_link, not os.path.islink, so a loop through a junction is cut.
    (tmp_path / "a.py").write_text("x\n")
    (tmp_path / "app").mkdir()
    (tmp_path / "app/up").symlink_to(tmp_path)
    monkeypatch.setattr(check.os.path, "islink", lambda p: False)
    assert sorted(check.Repo(tmp_path).files()) == ["a.py"]


def test_a_backward_range_is_worked_out_once_per_pattern():
    check._backward_range.cache_clear()
    for _ in range(3):
        check._segment_match("x", "[user-id]")
    assert check._backward_range.cache_info().misses == 1


def test_find_copy_skips_an_installed_package_and_finds_a_copy_without_py(tmp_path):
    root = repo(tmp_path, [prim()])
    head = Path(check.__file__).read_text()
    (root / "env/lib/python3.13/site-packages/seams").mkdir(parents=True)
    (root / "env/lib/python3.13/site-packages/seams/check.py").write_text(head)
    assert check.find_copy(root) is None
    (root / "bin").mkdir()
    (root / "bin/seams-check").write_text(head)
    assert check.find_copy(root) == "bin/seams-check"
    assert check._is_checker(root, "bin/seams-check") and not check._is_checker(
        root, "env/lib/python3.13/site-packages/seams/check.py")


def test_a_packet_asks_for_a_file_when_the_primitive_is_a_folder(tmp_path):
    from seams import verdict
    root = repo(tmp_path, [prim(code=["app"])])
    s = check.load(root / "seams.json")["seams"][0]
    prims = check.primitives_for(root)
    assert "name one file in it as the target" in verdict._seam_md(1, s, check.Repo(root), prims)
    (root / "seams.primitives.json").write_text(json.dumps({"primitives_version": 1, "primitives": [prim()]}))
    assert "use it as the target" in verdict._seam_md(1, s, check.Repo(root), check.primitives_for(root))


def test_the_map_with_an_unencodable_path_or_a_huge_number_is_a_problem_not_a_crash(tmp_path, capsys):
    root = repo(tmp_path, [prim(code=["app/\ud83d.py"])])
    assert check.main(["--root", str(root)]) == 1
    assert "holds a character no file name can hold" in capsys.readouterr().out
    (root / "seams.primitives.json").write_text('{"primitives_version": 1, "primitives": [], "x": ' + "9" * 5000 + "}")
    assert check.main(["--root", str(root)]) == 1
    assert "seams.primitives.json: cannot be read" in capsys.readouterr().out


def test_the_mcp_check_says_it_covers_the_map_and_the_notes():
    tool = next(t for t in check.MCP_TOOLS if t["name"] == "seams_check")
    assert "primitive" in tool["description"] and "notes" in tool["description"]
