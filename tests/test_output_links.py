"""A repo can commit links in .seams-scan. No command may write or delete through one."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess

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


WRITING = {"merge": ["--apply"], "verify": ["--collect"], "rerate": ["--collect"], "tie": ["--collect"]}


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                   capture_output=True)


def contents(folder):
    return {p.name: p.read_text() for p in folder.iterdir()}


def test_the_list_holds_every_command_that_takes_out():
    sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    takes_out = {name for name, p in sub.choices.items() if any("--out" in a.option_strings for a in p._actions)}
    assert takes_out == set(COMMANDS)
    assert set(cli.WRITES) == takes_out | {"init"}


def test_the_files_each_command_writes_use_the_real_baseline_name():
    from seams.scan import BASELINE
    assert {f for files in cli.WRITES.values() for f in files} == {"seams.json", BASELINE}


@pytest.mark.parametrize("command", sorted(set(COMMANDS) - cli.READ_ONLY))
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


@pytest.mark.parametrize("command", sorted(COMMANDS))
@pytest.mark.parametrize("name", ["seams.json", "seams.baseline.json"])
def test_a_repo_file_that_leads_outside_stops_only_the_commands_that_write_it(repo, capsys, command, name):
    root, outside = repo
    if (root / name).exists():
        (root / name).unlink()
    (outside / "shared.json").write_text(json.dumps({"schema_version": 1, "seams": [SEAM]}))
    (root / name).symlink_to(outside / "shared.json")
    before = contents(outside)
    extra = WRITING.get(command, [])
    if extra:  # without the flag it writes only to the output folder
        cli.main([command, *COMMANDS[command], "--root", str(root)])
        assert "leads outside the repo" not in capsys.readouterr().err
    code = cli.main([command, *COMMANDS[command], *extra, "--root", str(root)])
    refused = "leads outside the repo" in capsys.readouterr().err
    assert refused == (name in cli.WRITES[command])
    assert code == 2 or not refused
    assert contents(outside) == before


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


@pytest.mark.parametrize("out", [".seams-scan/sub", ".seams-scan/../x", "nested/deep/sub"])
def test_a_link_above_the_output_folder_counts(repo, monkeypatch, out):
    root, outside = repo
    (outside / "sub/packets").mkdir(parents=True)
    (outside / "sub/leads.md").write_text("keep\n")
    (root / ".seams-scan").symlink_to(outside / "sub" if ".." in out else outside)
    (root / "nested").mkdir()
    (root / "nested/deep").symlink_to(outside)
    monkeypatch.chdir(root)
    for typed in (out, str(root) + "/" + out):
        assert cli.main(["scan", "--out", typed]) == 2
    assert (outside / "sub/leads.md").read_text() == "keep\n"
    assert not (outside / "sub/leads.json").exists() and not (outside / "x").exists()


def test_the_users_own_link_outside_the_repo_is_fine_unless_it_leads_to_the_repos_link(repo, tmp_path):
    root, outside = repo
    (tmp_path / "disk").mkdir()
    (tmp_path / "scans").symlink_to("disk")
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "scans")]) == 0
    assert (tmp_path / "disk/leads.json").is_file()
    (root / "planted").symlink_to(outside)
    (tmp_path / "scans").unlink()
    (tmp_path / "scans").symlink_to(root / "planted")
    before = contents(outside)
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "scans")]) == 2
    assert contents(outside) == before


def test_a_package_may_share_the_registry_at_the_top_of_its_repo(repo, capsys):
    root, outside = repo
    (root / "pkg").mkdir()
    for f in ("a.py", "b.py"):
        (root / "pkg" / f).write_text("x\n")
    (root / "pkg/seams.json").symlink_to("../seams.json")
    (root / ".git").mkdir()
    for command in (["scan"], ["rerate"], ["rerate", "--collect"], ["verify"], ["verify", "--collect"]):
        assert cli.main([*command, "--root", str(root / "pkg")]) == 0, capsys.readouterr().err
    # Only a file of the same name: another file in the repo is not a registry to overwrite.
    (root / "pkg/seams.json").unlink()
    (root / "other.json").write_text((root / "seams.json").read_text())
    (root / "pkg/seams.json").symlink_to("../other.json")
    assert cli.main(["rerate", "--collect", "--root", str(root / "pkg")]) == 2
    assert "leads outside the repo" in capsys.readouterr().err


def test_a_registry_the_user_names_by_a_link_the_repo_ships_is_refused(repo):
    root, outside = repo
    (outside / "shared.json").write_text((root / "seams.json").read_text())
    (root / "other.json").symlink_to(outside / "shared.json")
    assert cli.main(["rerate", "--collect", "--root", str(root), "--registry", str(root / "other.json")]) == 2


def test_a_link_loop_is_a_message_not_a_crash(repo, capsys):
    root, _ = repo
    (root / "seams.json").unlink()
    (root / "seams.json").symlink_to("seams.json")
    for command in (["rerate", "--collect", "--registry", str(root / "seams.json")], ["apply"], ["init"]):
        assert cli.main([*command, "--root", str(root)]) == 2
        assert "leads nowhere" in capsys.readouterr().err
    assert cli.main(["scan", "--root", str(root)]) == 0
    (root / ".seams-scan/x").symlink_to("x")
    assert cli.main(["scan", "--root", str(root)]) == 2


def test_a_bad_checker_path_is_not_blamed_on_a_link(repo, capsys):
    root, _ = repo
    for path, said in (("../x.py", "leaves the repo"), ("/tmp/zzz.py", "is absolute")):
        assert cli.main(["init", "--root", str(root), "--checker", path]) == 2
        err = capsys.readouterr().err
        assert said in err and "link" not in err


def test_init_ignores_the_files_it_does_not_write(repo):
    root, outside = repo
    (root / "seams.baseline.json").symlink_to(outside / "data.json")
    (outside / "shared.json").write_text((root / "seams.json").read_text())
    (root / "seams.json").unlink()
    (root / "seams.json").symlink_to(outside / "shared.json")
    before = contents(outside)
    assert cli.main(["init", "--root", str(root)]) == 0
    assert contents(outside) == before


@pytest.mark.parametrize("command", [["scan"], ["init"], ["notes"], ["split"]])
def test_a_root_the_repo_links_outside_is_refused(repo, monkeypatch, capsys, command):
    root, outside = repo
    git(root, "init", "-q")
    (root / "pkg").symlink_to(outside)
    git(root, "add", "pkg")
    (outside / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": [], "notes": "claude-md"}))
    before = contents(outside)
    monkeypatch.chdir(root)
    assert cli.main([*command, "--root", "pkg"]) == 2
    assert "leads outside the repo" in capsys.readouterr().err
    assert contents(outside) == before


def test_a_root_the_repo_links_to_its_own_folder_works(repo, monkeypatch):
    root, _ = repo
    (root / ".git").mkdir()
    (root / "real").mkdir()
    (root / "real/a.py").write_text("x\n")
    (root / "alias").symlink_to("real")
    monkeypatch.chdir(root)
    assert cli.main(["scan", "--root", "alias"]) == 0
    assert (root / "real/.seams-scan/leads.json").is_file()


def test_a_link_in_the_repo_around_a_submodule_counts(repo, monkeypatch):
    root, outside = repo
    git(root, "init", "-q")
    (root / "sub").mkdir()
    (root / "sub/a.py").write_text("x\n")
    git(root / "sub", "init", "-q")
    (root / "scans").symlink_to(outside)
    git(root, "add", "scans")
    before = contents(outside)
    monkeypatch.chdir(root)
    assert cli.main(["scan", "--root", "sub", "--out", "scans"]) == 2
    assert contents(outside) == before


@pytest.mark.skipif(os.name != "posix", reason="POSIX paths")
def test_two_slashes_at_the_start_change_nothing(repo, tmp_path):
    root, outside = repo
    (root / ".seams-scan").symlink_to(outside)
    (tmp_path / "mine").symlink_to("/" + str(root / ".seams-scan"))  # the user's link, with // in its target
    before = contents(outside)
    for out in ("/" + str(root / ".seams-scan"), str(tmp_path / "mine")):
        assert cli.main(["scan", "--root", str(root), "--out", out]) == 2
    assert contents(outside) == before


@pytest.mark.parametrize("git", [".git", ".GIT"])
def test_init_never_writes_into_gits_own_folder(repo, capsys, git):
    root, _ = repo
    (root / git / "hooks").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "scripts/seams_check.py").symlink_to(f"../{git}/hooks/pre-commit")
    assert cli.main(["init", "--root", str(root)]) == 2
    assert "git's own folder" in capsys.readouterr().err
    assert not (root / git / "hooks/pre-commit").exists()


def test_schema_write_does_not_follow_a_link_out_of_the_repo(repo, tmp_path, monkeypatch):
    root, outside = repo
    git(root, "init", "-q")
    (root / "schema").symlink_to(outside)
    git(root, "add", "schema")
    monkeypatch.chdir(root)
    assert cli.main(["schema", "--write", "schema/s.json"]) == 2
    assert not (outside / "s.json").exists()
    (tmp_path / "mine").symlink_to(outside)  # the user's own link, outside every repo
    assert cli.main(["schema", "--write", str(tmp_path / "mine/s.json")]) == 0


@pytest.fixture
def needs_git():
    if not shutil.which("git"):
        pytest.skip("needs git")


def test_a_link_the_user_made_and_git_does_not_track_is_the_users(repo, tmp_path, needs_git):
    root, outside = repo
    git(root, "init", "-q")
    (root / ".gitignore").write_text(".seams-scan\n")
    (tmp_path / "scratch").mkdir()
    (root / ".seams-scan").symlink_to(tmp_path / "scratch")
    assert cli.main(["scan", "--root", str(root)]) == 0
    assert (tmp_path / "scratch/leads.json").is_file()
    git(root, "add", "-f", ".seams-scan")  # the same link, committed: a clone would have it
    assert cli.main(["scan", "--root", str(root)]) == 2


def test_a_home_folder_kept_in_git_does_not_make_the_users_links_shipped(tmp_path, needs_git):
    home, proj = tmp_path / "home", tmp_path / "data/proj"
    home.mkdir()
    proj.mkdir(parents=True)
    (proj / "a.py").write_text("x\n")
    git(home, "init", "-q")
    (home / "proj").symlink_to(proj)
    assert cli.main(["scan", "--root", str(home / "proj")]) == 0
    assert (proj / ".seams-scan/leads.json").is_file()


def test_when_git_cannot_say_a_link_counts_as_shipped(repo, capsys):
    root, outside = repo
    (root / ".git").mkdir()  # not a repo git can read
    (root / ".seams-scan").symlink_to(outside)
    assert cli.main(["scan", "--root", str(root)]) == 2
    assert not (outside / "leads.json").exists()


def test_a_tracked_link_whose_case_differs_still_counts(repo, needs_git):
    root, outside = repo
    git(root, "init", "-q")
    (root / ".seams-scan").symlink_to(outside)
    blob = subprocess.run(["git", "-C", str(root), "hash-object", "-w", "--stdin"], input=str(outside).encode(),
                          capture_output=True, check=True).stdout.decode().strip()
    git(root, "update-index", "--add", "--cacheinfo", f"120000,{blob},.Seams-Scan")
    assert cli.main(["scan", "--root", str(root)]) == 2


def test_out_dot_ignores_links_in_folders_seamreg_never_writes(repo):
    root, _ = repo
    (root / "node_modules/.bin").mkdir(parents=True)
    (root / "node_modules/.bin/x").symlink_to("../x")
    (root / ".venv/bin").mkdir(parents=True)
    (root / ".venv/bin/python").symlink_to("/usr/bin/python3")
    (root / "venv").symlink_to(".venv")  # a skipped folder that is itself a link
    assert cli.main(["scan", "--root", str(root), "--out", str(root)]) == 0
    (root / "packets").mkdir()
    (root / "packets/p.md").symlink_to("../a.py")
    assert cli.main(["split", "--root", str(root), "--out", str(root)]) == 2


@pytest.mark.parametrize("command", sorted(cli.READ_ONLY))
def test_commands_that_only_read_run_through_a_link_and_change_nothing(repo, capsys, command):
    root, outside = repo
    cli.main(["scan", "--root", str(root)])
    shutil.rmtree(outside)
    (root / ".seams-scan").rename(outside)  # the whole folder now lives behind a link
    (root / ".seams-scan").symlink_to(outside)
    before = contents(outside)
    capsys.readouterr()
    cli.main([command, *COMMANDS[command], "--root", str(root)])
    assert "is a link" not in capsys.readouterr().err
    assert contents(outside) == before
