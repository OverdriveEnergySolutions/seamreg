"""A repo can commit links in .seams-scan. No command may write or delete through one."""
from __future__ import annotations

import argparse
import json

import pytest

from seams import cli

SEAM = {"id": "s1", "title": "S", "kind": "vocabulary", "must_agree": "Same.", "risk": "high", "consequence": "c",
        "copies": [{"path": "a.py"}, {"path": "b.py"}]}

# Every command that takes --out, with the arguments it needs to start.
COMMANDS = {
    "scan": [], "split": [], "merge": [], "apply": [], "verify": [], "rerate": [], "verdict": [], "tie": ["s1"], "baseline": [],
    "report-miss": ["--changed", "a.py", "--missed", "b.py", "--rule", "Same."], "looked-at": ["."],
    "presets": [], "run": ["stop"], "spend": [], "next": [], "triage": [],
}


@pytest.fixture
def repo(tmp_path):
    root, outside = tmp_path / "repo", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    for f in ("a.py", "b.py"):
        (root / f).write_text("x\n")
    (root / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": [SEAM]}))
    (outside / "notes.md").write_text("keep\n")
    (outside / "data.json").write_text("[]")
    try:
        (tmp_path / "probe").symlink_to(outside)
    except OSError:
        pytest.skip("this system cannot make links")
    return root, outside


def contents(folder):
    return {p.name: p.read_text() for p in folder.iterdir()}


def test_the_list_holds_every_command_that_takes_out():
    sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    takes_out = {name for name, p in sub.choices.items() if any("--out" in a.option_strings for a in p._actions)}
    assert takes_out == set(COMMANDS)


@pytest.mark.parametrize("command", sorted(COMMANDS))
@pytest.mark.parametrize("where", [".seams-scan", ".seams-scan/packets", ".seams-scan/verify/results",
                                   ".seams-scan/brief.md"])
def test_a_link_in_the_output_folder_stops_every_command(repo, capsys, command, where):
    root, outside = repo
    link = root / where
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside / "notes.md" if where.endswith(".md") else outside)
    before = contents(outside)
    assert cli.main([command, *COMMANDS[command], "--root", str(root)]) == 2
    assert "is a link" in capsys.readouterr().err
    assert contents(outside) == before


def test_a_dangling_link_and_a_chosen_out_folder_count_too(repo, tmp_path):
    root, outside = repo
    out = tmp_path / "chosen"
    out.mkdir()
    (out / "leads.md").symlink_to(outside / "new.md")
    assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
    assert not (outside / "new.md").exists()


@pytest.mark.parametrize("name", ["seams.json", "seams.baseline.json"])
def test_a_repo_file_that_leads_outside_stops_the_command(repo, capsys, name):
    root, outside = repo
    (root / name).unlink() if (root / name).exists() else None
    (root / name).symlink_to(outside / "new.json")
    assert cli.main(["scan", "--root", str(root)]) == 2
    assert "leads outside the repo" in capsys.readouterr().err
    assert not (outside / "new.json").exists()


def test_init_writes_neither_file_outside(repo):
    root, outside = repo
    (root / "scripts").symlink_to(outside)
    before = contents(outside)
    assert cli.main(["init", "--root", str(root)]) == 2
    (root / "scripts").unlink()
    (root / "seams.json").unlink()
    (root / "seams.json").symlink_to(outside / "new.json")
    assert cli.main(["init", "--root", str(root)]) == 2
    assert contents(outside) == before


def test_links_that_stay_inside_the_repo_still_work(repo, capsys):
    root, _ = repo
    (root / "config").mkdir()
    (root / "seams.json").rename(root / "config/seams.json")
    (root / "seams.json").symlink_to("config/seams.json")
    (root / "tools").mkdir()
    (root / "scripts").symlink_to("tools")
    assert cli.main(["init", "--root", str(root)]) == 0
    assert (root / "tools/seams_check.py").is_file()
    assert cli.main(["scan", "--root", str(root)]) == 0
    assert cli.main(["rerate", "--root", str(root)]) == 0


def test_a_repo_reached_through_a_link_still_works(repo, tmp_path):
    root, _ = repo
    (tmp_path / "shortcut").symlink_to(root)
    assert cli.main(["scan", "--root", str(tmp_path / "shortcut")]) == 0
    assert cli.main(["verify", "--root", str(tmp_path / "shortcut")]) == 0


def test_a_registry_the_user_names_is_the_users_choice(repo):
    root, outside = repo
    (outside / "seams.json").write_text((root / "seams.json").read_text())
    assert cli.main(["rerate", "--root", str(root), "--registry", str(outside / "seams.json")]) == 0


def test_a_command_that_only_reads_accepts_a_registry_kept_elsewhere(repo):
    root, outside = repo
    (root / "seams.json").rename(outside / "seams.json")
    (root / "seams.json").symlink_to(outside / "seams.json")
    assert cli.main(["check", "--root", str(root)]) == 0
