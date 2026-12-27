"""A repo can commit links in .seams-scan. No command may write or delete through one."""
from __future__ import annotations

import argparse
import json
import os

import pytest

from seams.scan import MARK as TEXT

MARK = TEXT.encode()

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
        if "--collect" in command:  # what an agent would write
            (root / "pkg/.seams-scan" / command[0] / "results/agent.json").write_text(
                '[{"id": "s1", "risk": "high"}]' if command[0] == "rerate" else "[]")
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
    (root / ".git").mkdir()
    (root / "pkg").symlink_to(outside)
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
    (root / ".git").mkdir()
    (root / "sub").mkdir()
    (root / "sub/a.py").write_text("x\n")
    (root / "sub/.git").write_text("gitdir: ../.git/modules/sub\n")
    (root / "scans").symlink_to(outside)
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
    (root / ".git").mkdir()
    (root / "schema").symlink_to(outside)
    monkeypatch.chdir(root)
    assert cli.main(["schema", "--write", "schema/s.json"]) == 2
    assert not (outside / "s.json").exists()
    (tmp_path / "mine").symlink_to(outside)  # the user's own link, outside every repo
    assert cli.main(["schema", "--write", str(tmp_path / "mine/s.json")]) == 0


@pytest.mark.parametrize("command", sorted(COMMANDS))
@pytest.mark.parametrize("git", [True, False])
def test_out_may_not_be_the_repo_or_a_folder_above_it(repo, monkeypatch, capsys, command, git):
    root, _ = repo
    if git:
        (root / ".git").mkdir()
    (root / ".gitignore").write_text("node_modules/\n")
    (root / "sub").mkdir()
    before = sorted(p.name for p in root.iterdir()), (root / ".gitignore").read_text()
    monkeypatch.chdir(root / "sub")
    for out in (".", str(root), "..", str(root.parent)):  # the last one is above the repo
        typed = ["--root", ".."] if out != "." else []
        code = cli.main([command, *COMMANDS[command], *typed, "--out", out])
        # Even a command that only reads: the link check would walk the whole repo.
        assert code == 2 and "the repo or a folder above it" in capsys.readouterr().err
    assert (sorted(p.name for p in root.iterdir()), (root / ".gitignore").read_text()) == before


@pytest.mark.parametrize("where", ["docs", "other/notes", "other", ".git"])
def test_a_typed_out_that_holds_files_seams_did_not_make_is_refused(repo, monkeypatch, capsys, where):
    root, _ = repo
    (root / ".git").mkdir()
    (root / ".git/HEAD").write_text("ref: refs/heads/main\n")
    (root / "docs").mkdir()
    (root / "docs/.gitignore").write_text("build/\n")
    (root / "other/notes").mkdir(parents=True)  # a folder in another repo
    (root / "other/.git").mkdir()
    (root / "other/notes/n.md").write_text("mine\n")
    (root / "other/notes/packets").mkdir()
    (root / "other/notes/packets/p.md").write_text("mine\n")
    monkeypatch.chdir(root)
    before = {p: p.read_text() for p in root.rglob("*") if p.is_file()}
    for command in ("scan", "split"):
        assert cli.main([command, "--out", where]) == 2
        said = "in git's own folder" if where == ".git" else "holds files that seams did not make"
        assert said in capsys.readouterr().err
    assert {p: p.read_text() for p in root.rglob("*") if p.is_file()} == before


def test_a_new_or_empty_folder_becomes_seams_own(repo, tmp_path, capsys):
    root, _ = repo
    for out in (tmp_path / "new/deep", tmp_path / "empty"):
        if out.name == "empty":
            out.mkdir()
        assert cli.main(["looked-at", ".", "--root", str(root), "--out", str(out)]) == 0
        assert (out / ".gitignore").read_bytes() == MARK
        assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 0, capsys.readouterr().err
        assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 0
    cli.main(["presets", "--root", str(root), "--out", str(tmp_path / "unmade")])  # it needs a scan first
    assert not (tmp_path / "unmade").exists()


@pytest.mark.parametrize("command", [["split"], ["merge"], ["baseline"]])
def test_a_command_that_fails_before_it_writes_leaves_no_folder(repo, tmp_path, capsys, command):
    root, _ = repo
    assert cli.main([*command, "--root", str(root), "--out", str(tmp_path / "typo")]) != 0
    assert not (tmp_path / "typo").exists()


def test_the_default_folder_is_seams_own_even_when_typed(repo, monkeypatch, capsys):
    root, _ = repo
    monkeypatch.chdir(root)
    assert cli.main(["looked-at", "."]) == 0
    assert (root / ".seams-scan/.gitignore").read_bytes() == MARK
    (root / ".seams-scan/.gitignore").unlink()  # a folder an older seamreg made, with no mark
    assert cli.main(["scan", "--out", ".seams-scan"]) == 0, capsys.readouterr().err


@pytest.mark.skipif(os.name != "posix", reason="needs a fifo and SIGALRM")
@pytest.mark.parametrize("kind", ["fifo", "link to a big file", "longer text"])
def test_only_a_small_plain_mark_counts(repo, tmp_path, kind):
    root, _ = repo
    out = tmp_path / "out"
    out.mkdir()
    (out / "x").write_text("x\n")
    if kind == "fifo":
        os.mkfifo(out / ".gitignore")
    elif kind == "link to a big file":
        (tmp_path / "big").write_text("*\n" + "x" * 100000)
        (out / ".gitignore").symlink_to(tmp_path / "big")
    else:
        (out / ".gitignore").write_bytes(MARK + b"!keep.md\n")  # the mark, then a line that un-ignores
    import signal
    def hung(*_):
        raise AssertionError("seams opened the pipe and waited on it")
    old = signal.signal(signal.SIGALRM, hung)
    signal.alarm(10)  # a fifo that seams opens blocks forever: fail, do not hang the run
    try:
        assert not cli._marked(out)
        assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def test_the_mark_is_the_text_scan_writes(repo, tmp_path):
    from seams import scan
    root, _ = repo
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o/.gitignore").read_bytes() == scan.MARK.encode()


@pytest.mark.parametrize("text", [b"# made by seams\n*", b"# made by seams\n*\n", b"# made by seams\r\n*\r\n",
                                  b"# made by seams\n*\n\n",
                                  b"# made by seams \r\n* \r\n",  # cmd.exe echo keeps the space before >
                                  b"\xef\xbb\xbf# made by seams\r\n*\r\n"])  # PowerShell 5.1 -Encoding UTF8
def test_a_mark_a_person_wrote_counts_with_any_line_ending(tmp_path, text):
    (tmp_path / "x").write_text("x\n")
    (tmp_path / ".gitignore").write_bytes(text)
    assert cli._marked(tmp_path)


def test_a_long_gitignore_that_starts_with_a_star_is_not_the_mark(tmp_path):
    (tmp_path / "x").write_text("x\n")
    (tmp_path / ".gitignore").write_bytes(MARK + b" " * 70 + b"\n!keep.md\n")
    assert not cli._marked(tmp_path)


def test_a_linked_mark_does_not_count_where_open_follows_links(tmp_path, monkeypatch):
    """On a system with no O_NOFOLLOW, such as Windows, only the look before the open stops a link."""
    (tmp_path / "real").write_bytes(MARK)
    (tmp_path / "out").mkdir()
    (tmp_path / "out/x").write_text("x\n")
    try:
        (tmp_path / "out/.gitignore").symlink_to(tmp_path / "real")
    except OSError:
        pytest.skip("this system makes no links")
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    assert not cli._marked(tmp_path / "out")


@pytest.mark.parametrize("text", [b"*", b"*\n", b"*\r\n"])
def test_another_tools_lone_star_is_not_the_mark(repo, tmp_path, capsys, text):
    """uv and other tools write a .gitignore of a lone "*". Such a folder is not seams' own."""
    root, _ = repo
    other = tmp_path / ".venv"
    (other / "packets").mkdir(parents=True)
    (other / "packets/keep.md").write_text("theirs\n")
    (other / ".gitignore").write_bytes(text)
    assert not cli._marked(other)
    for command in ("scan", "split"):
        assert cli.main([command, "--root", str(root), "--out", str(other)]) == 2
        assert "'# made by seams' and '*'" in capsys.readouterr().err
    assert (other / "packets/keep.md").read_text() == "theirs\n"
    assert (other / ".gitignore").read_bytes() == text


def test_a_default_folder_an_older_seams_marked_still_works(repo, capsys):
    root, _ = repo
    (root / ".seams-scan").mkdir()
    (root / ".seams-scan/looked-at.json").write_text("{}")
    (root / ".seams-scan/.gitignore").write_text("*\n")
    assert cli.main(["scan", "--root", str(root), "--out", str(root / ".seams-scan")]) == 0, capsys.readouterr().err
    assert (root / ".seams-scan/.gitignore").read_bytes() == MARK  # scan writes the new one


@pytest.mark.parametrize("command", sorted(cli.ONLY_READ))
def test_a_command_that_only_reads_writes_no_mark(repo, capsys, command):
    root, _ = repo
    (root / ".seams-scan").mkdir()
    (root / ".seams-scan/looked-at.json").write_text("{}")
    cli.main([command, "--root", str(root)])
    assert "stopped before" not in capsys.readouterr().err  # it ran
    assert not (root / ".seams-scan/.gitignore").exists()


def test_a_typed_out_through_a_shipped_link_is_named_as_a_link(repo, monkeypatch, capsys, tmp_path):
    root, _ = repo
    (root / ".git").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/mine.md").write_text("mine\n")
    (root / "results").symlink_to(tmp_path / "docs")
    monkeypatch.chdir(root)
    assert cli.main(["scan", "--out", "results"]) == 2
    err = capsys.readouterr().err
    assert "results is a link" in err and "made by seams" not in err
    assert sorted(os.listdir(tmp_path / "docs")) == ["mine.md"]


@pytest.mark.parametrize("step", ["rerate", "verify", "tie"])
def test_collect_with_no_results_says_so_and_changes_nothing(repo, tmp_path, capsys, step):
    root, _ = repo
    before = (root / "seams.json").read_bytes()
    for out in (tmp_path / "typo", tmp_path / "empty"):
        if out.name == "empty":
            out.mkdir()
        assert cli.main([step, "--collect", "--root", str(root), "--out", str(out)]) == 2
        assert "nothing to collect" in capsys.readouterr().err
        assert not os.listdir(out) if out.exists() else True
    assert not (tmp_path / "typo").exists()
    (root / ".seams-scan" / step / "results").mkdir(parents=True)  # the agents have not written yet
    assert cli.main([step, "--collect", "--root", str(root)]) == 2
    assert "holds no results" in capsys.readouterr().err
    assert (root / "seams.json").read_bytes() == before


def test_a_default_folder_that_is_a_file_gets_advice_without_out(repo, capsys):
    root, _ = repo
    (root / ".seams-scan").write_text("x\n")
    assert cli.main(["scan", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "is a file, not a folder" in err and "leave --out off" not in err and "Move or remove" in err


@pytest.mark.skipif(os.name != "posix", reason="Windows drops '..' before it follows a link")
def test_dot_dot_after_a_link_to_nothing_is_named(repo, tmp_path, monkeypatch, capsys):
    root, _ = repo
    (tmp_path / "here").mkdir()
    (tmp_path / "here/dl").symlink_to(tmp_path / "nowhere/deep")
    monkeypatch.chdir(tmp_path / "here")
    assert cli.main(["scan", "--root", str(root), "--out", "dl/../x"]) == 2
    assert "is a link to a folder that does not exist" in capsys.readouterr().err
    assert not (tmp_path / "nowhere").exists()


def test_a_trailing_tab_is_not_the_mark(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / ".gitignore").write_bytes(MARK.replace(b"*\n", b"*\t\n"))  # git reads that as another pattern
    assert not cli._marked(out)


def test_a_root_that_is_a_file_is_not_an_out_problem(tmp_path, capsys):
    (tmp_path / "afile").write_text("x\n")
    assert cli.main(["scan", "--root", str(tmp_path / "afile")]) != 0
    assert "--out" not in capsys.readouterr().err


@pytest.mark.skipif(os.name != "posix", reason="Windows drops '..' before it follows a link")
def test_dot_dot_after_a_link_goes_up_from_where_the_link_led(repo, tmp_path, monkeypatch, capsys):
    root, _ = repo
    (tmp_path / "a/b").mkdir(parents=True)
    (tmp_path / "a/x").write_text("a file\n")
    (tmp_path / "here").mkdir()
    (tmp_path / "here/mylink").symlink_to(tmp_path / "a/b")
    monkeypatch.chdir(tmp_path / "here")
    assert cli.main(["scan", "--root", str(root), "--out", "mylink/../x"]) == 2
    assert "a/x is a file, not a folder" in capsys.readouterr().err
    (tmp_path / "here/x").write_text("a file here, which the old text walk looked at\n")
    assert cli.main(["scan", "--root", str(root), "--out", "mylink/../y"]) == 0, capsys.readouterr().err
    assert (tmp_path / "a/y/.gitignore").read_bytes() == MARK


def test_a_link_in_a_folder_a_read_only_command_reads_says_it_reads(repo, capsys):
    root, _ = repo
    (root / ".seams-scan").mkdir()
    (root / ".seams-scan/x").symlink_to("nowhere")
    assert cli.main(["next", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "`seams next` reads there" in err and "can write" not in err


def test_the_default_folder_has_one_name():
    import seams
    top = __import__("pathlib").Path(seams.__file__).parent
    found = {p.relative_to(top).as_posix(): p.read_text(encoding="utf-8").count('".seams-scan"')
             for p in top.rglob("*.py")}
    assert {name: n for name, n in found.items() if n} == {"__init__.py": 1}  # OUT_DIR


def test_a_failed_command_does_not_mark_the_empty_folder_it_was_given(repo, tmp_path):
    root, _ = repo
    (tmp_path / "notes").mkdir()
    assert cli.main(["split", "--root", str(root), "--out", str(tmp_path / "notes")]) != 0
    assert not os.listdir(tmp_path / "notes")


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a folder this user cannot write")
def test_a_mark_that_cannot_be_written_does_not_fail_the_command(repo, capsys):
    root, _ = repo
    folder = root / ".seams-scan"
    folder.mkdir()
    (folder / "looked-at.json").write_text("{}")  # an older seams made it, with no mark
    folder.chmod(0o500)
    try:
        assert cli.main(["spend", "--root", str(root)]) == 0
    finally:
        folder.chmod(0o700)
    assert not (folder / ".gitignore").exists()


def test_only_the_did_not_make_refusal_says_to_add_a_gitignore(repo, monkeypatch, capsys, tmp_path):
    root, _ = repo
    monkeypatch.chdir(root)
    assert cli.main(["scan", "--out", "."]) == 2
    assert "made by seams" not in capsys.readouterr().err
    (tmp_path / "x").mkdir()
    (tmp_path / "x/n.md").write_text("n\n")
    assert cli.main(["scan", "--out", str(tmp_path / "x")]) == 2
    assert "'# made by seams' and '*'" in capsys.readouterr().err


def test_an_out_in_the_same_git_folder_as_the_repo_is_refused(tmp_path):
    root = tmp_path / "srv/.git/worktrees-co/proj"
    root.mkdir(parents=True)
    (root / "a.py").write_text("x\n")
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "srv/.git/newdir")]) == 2
    assert not (tmp_path / "srv/.git/newdir").exists()


def test_a_mark_a_windows_editor_wrote_still_counts(tmp_path):
    (tmp_path / "x").write_text("x\n")
    (tmp_path / ".gitignore").write_bytes(MARK.replace(b"\n", b"\r\n"))
    assert cli._marked(tmp_path)


def test_a_folder_made_through_the_users_own_link_is_marked(repo, tmp_path, capsys):
    root, _ = repo
    (tmp_path / "real").mkdir()
    (tmp_path / "lnk").symlink_to(tmp_path / "real")
    assert cli.main(["looked-at", ".", "--root", str(root), "--out", str(tmp_path / "lnk")]) == 0
    assert (tmp_path / "real/.gitignore").read_bytes() == MARK
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "lnk")]) == 0, capsys.readouterr().err


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a folder this user cannot list")
def test_a_command_that_only_reads_never_claims_a_folder(repo, tmp_path):
    root, _ = repo
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "notes.md").write_text("mine\n")
    mine.chmod(0o300)
    try:
        for command in sorted(cli.ONLY_READ):
            cli.main([command, "--root", str(root), "--out", str(mine)])
    finally:
        mine.chmod(0o700)
    assert not (mine / ".gitignore").exists()
    assert cli.main(["looked-at", ".", "--root", str(root), "--out", str(mine)]) == 2


@pytest.mark.parametrize("out", [".git/seams", "pkg/../.git/seams", ".GIT/seams"])
def test_a_new_folder_in_gits_own_folder_is_refused(repo, monkeypatch, capsys, out):
    root, _ = repo
    (root / ".git").mkdir()
    (root / ".GIT").mkdir()
    (root / "pkg").mkdir()
    (root / "pkg/a.py").write_text("x\n")
    monkeypatch.chdir(root)
    for typed_root in (".", "pkg"):
        assert cli.main(["scan", "--root", typed_root, "--out", out]) == 2
        assert "in git's own folder" in capsys.readouterr().err
    assert not (root / ".git/seams").exists()


def test_a_repo_that_lives_under_a_git_folder_can_still_name_an_out(tmp_path):
    root = tmp_path / "srv/.git/worktrees-co/proj"
    root.mkdir(parents=True)
    (root / "a.py").write_text("x\n")
    assert cli.main(["scan", "--root", str(root), "--out", str(root / "results")]) == 0


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a folder this user cannot list")
def test_commands_that_only_read_are_not_stopped_by_a_folder_they_cannot_list(repo, capsys):
    root, _ = repo
    cli.main(["scan", "--root", str(root)])
    locked = root / ".seams-scan/reviews"
    locked.mkdir()
    locked.chmod(0o300)
    try:
        for command in sorted(cli.ONLY_READ):
            cli.main([command, "--root", str(root)])
            assert "cannot be listed" not in capsys.readouterr().err
        assert cli.main(["split", "--root", str(root)]) == 2
    finally:
        locked.chmod(0o700)


def test_a_mark_that_is_a_link_does_not_count(repo, tmp_path):
    root, _ = repo
    (tmp_path / "mark").write_bytes(MARK)
    (tmp_path / "out").mkdir()
    (tmp_path / "out/.gitignore").symlink_to(tmp_path / "mark")
    assert not cli._marked(tmp_path / "out")
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "out")]) == 2
    assert (tmp_path / "mark").read_bytes() == MARK


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a folder this user cannot list")
def test_a_typed_out_seams_cannot_list_is_named_as_such(repo, tmp_path, capsys):
    root, _ = repo
    out = tmp_path / "locked"
    out.mkdir()
    out.chmod(0o300)
    try:
        assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
        err = capsys.readouterr().err
        assert "cannot be listed" in err and "did not make" not in err
    finally:
        out.chmod(0o700)


def test_the_repo_named_another_way_is_still_the_repo(repo, monkeypatch, capsys):
    """A disk that ignores case gives one folder two names. samefile sees through that. Here a second
    folder stands in for the other name."""
    root, _ = repo
    real_samefile = os.path.samefile
    other = root.parent / "stand-in"  # not REPO: on a disk that ignores case, that is the repo itself
    other.mkdir()
    def samefile(a, b):
        return real_samefile(root if os.path.realpath(a) == os.path.realpath(other) else a, b)
    monkeypatch.setattr(os.path, "samefile", samefile)
    assert cli.main(["scan", "--root", str(root), "--out", str(other)]) == 2
    assert "the repo or a folder above it" in capsys.readouterr().err


@pytest.mark.parametrize("kind", ["file", "dangling link"])
def test_an_out_that_is_not_a_folder_is_not_called_unreadable(repo, tmp_path, capsys, kind):
    root, _ = repo
    out = tmp_path / "results"
    if kind == "file":
        out.write_text("x\n")
    else:
        out.symlink_to(tmp_path / "gone")
    args = cli.build_parser().parse_args(["scan", "--root", str(root), "--out", str(out)])
    assert cli.unread_problem(args) is None
    if kind == "file":
        assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
        assert "is a file, not a folder" in capsys.readouterr().err
        assert out.read_text() == "x\n"
    else:
        assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
        assert "a link to a folder that does not exist" in capsys.readouterr().err
    assert not (tmp_path / "gone").exists()


def test_a_link_with_a_common_folder_name_still_counts(repo, capsys):
    root, outside = repo
    (root / ".seams-scan/packets").mkdir(parents=True)
    (root / ".seams-scan/packets/node_modules").symlink_to(outside)
    assert cli.main(["split", "--root", str(root)]) == 2
    assert "packets/node_modules is a link" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a folder this user cannot list")
def test_a_folder_seams_cannot_list_stops_the_command(repo, capsys):
    root, outside = repo
    locked = root / ".seams-scan/packets"
    locked.mkdir(parents=True)
    (locked / "p.md").symlink_to(outside / "notes.md")
    locked.chmod(0o300)  # it can be entered but not listed
    try:
        assert cli.main(["split", "--root", str(root)]) == 2
        err = capsys.readouterr().err
        assert "cannot be listed" in err and "Make it readable" in err and "remove" not in err
    finally:
        locked.chmod(0o700)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a folder this user cannot list")
def test_a_shipped_link_is_named_before_any_walk_through_it(repo, tmp_path, capsys):
    root, _ = repo
    big = tmp_path / "big"
    (big / "locked").mkdir(parents=True)
    (big / "locked").chmod(0o300)
    (root / ".seams-scan").symlink_to(big)
    try:
        assert cli.main(["scan", "--root", str(root)]) == 2
        err = capsys.readouterr().err
        assert ".seams-scan is a link" in err and "cannot be listed" not in err
    finally:
        (big / "locked").chmod(0o700)


def test_a_git_folder_the_download_shipped_cannot_vouch_for_a_link(repo):
    import shutil
    import subprocess
    if not shutil.which("git"):
        pytest.skip("needs git")
    root, outside = repo
    subprocess.run(["git", "init", "-q", str(root)], check=True)  # nothing in its index
    (root / ".seams-scan").symlink_to(outside)
    before = contents(outside)
    assert cli.main(["scan", "--root", str(root)]) == 2
    assert contents(outside) == before


def test_the_lines_the_refusal_names_make_a_mark(repo, tmp_path, capsys):
    import re
    root, _ = repo
    (tmp_path / "x").mkdir()
    (tmp_path / "x/n.md").write_text("n\n")
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "x")]) == 2
    lines = re.findall(r"'([^']*)'", capsys.readouterr().err.split("these lines:")[1])
    (tmp_path / "x/.gitignore").write_text("\n".join(lines) + "\n")
    assert cli._marked(tmp_path / "x")
    assert cli.main(["scan", "--root", str(root), "--out", str(tmp_path / "x")]) == 0


def test_an_upgraded_folder_with_the_old_mark_is_told_to_replace_it(repo, tmp_path, capsys):
    root, _ = repo
    out = tmp_path / "results"
    out.mkdir()
    (out / "leads.json").write_text("{}")
    (out / ".gitignore").write_text("*\n")  # what scan wrote before
    assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
    assert "replace that file, as a UTF-8 text file of exactly these lines" in capsys.readouterr().err
    for command in sorted(cli.ONLY_READ):  # a command that only reads may still read it
        cli.main([command, "--root", str(root), "--out", str(out)])
        assert "stopped before" not in capsys.readouterr().err  # it ran
    (out / ".gitignore").unlink()  # the oldest seams wrote none
    assert cli.main(["scan", "--root", str(root), "--out", str(out)]) == 2
    err = capsys.readouterr().err
    assert "add one there, as a UTF-8 text file" in err and "replace" not in err


def test_a_default_folder_that_is_a_link_does_not_make_its_target_seams_own(repo, tmp_path, capsys):
    root, _ = repo
    (root / ".git").mkdir()
    theirs = tmp_path / "theirs"
    (theirs / "packets").mkdir(parents=True)
    (theirs / "packets/keep.md").write_text("theirs\n")
    (root / ".seams-scan").symlink_to(theirs)
    assert cli.main(["scan", "--root", str(root)]) == 2
    assert cli.main(["split", "--root", str(root), "--out", str(theirs)]) == 2
    assert "did not make" in capsys.readouterr().err
    assert (theirs / "packets/keep.md").read_text() == "theirs\n"
    assert not (theirs / ".gitignore").exists()


def test_presets_moves_no_damaged_run_record(repo):
    from seams import spend
    root, _ = repo
    cli.main(["scan", "--root", str(root)])
    record = spend._dir(root / ".seams-scan") / spend.HEADER
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("not a run record")
    cli.main(["presets", "--root", str(root)])
    assert record.read_text() == "not a run record"


@pytest.mark.parametrize("typed", ["results/", "results/sub", "./results/."])
def test_a_file_anywhere_on_the_out_path_is_named(repo, monkeypatch, capsys, typed):
    root, _ = repo
    monkeypatch.chdir(root)
    (root / "results").write_text("x\n")
    assert cli.main(["scan", "--out", typed]) == 2
    assert "is a file, not a folder" in capsys.readouterr().err


def test_a_default_folder_that_is_a_file_is_named(repo, capsys):
    root, _ = repo
    (root / ".seams-scan").write_text("x\n")
    assert cli.main(["scan", "--root", str(root)]) == 2
    assert "is a file, not a folder" in capsys.readouterr().err


@pytest.mark.skipif(os.name != "posix", reason="needs a fifo and SIGALRM")
@pytest.mark.parametrize("name", [".gitignore", "leads.json", "leads.md"])
def test_a_pipe_in_the_output_folder_stops_the_command(repo, capsys, name):
    import signal
    root, _ = repo
    (root / ".seams-scan").mkdir()
    os.mkfifo(root / ".seams-scan" / name)
    def hung(*_):
        raise AssertionError("seams opened the pipe and waited on it")
    old = signal.signal(signal.SIGALRM, hung)
    signal.alarm(10)
    try:
        for command in ("scan", "presets", "next"):
            assert cli.main([command, "--root", str(root)]) == 2
            assert "special file" in capsys.readouterr().err
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


@pytest.mark.skipif(os.name != "posix", reason="needs a fifo and SIGALRM")
def test_a_mark_swapped_after_the_look_does_not_count(tmp_path, monkeypatch):
    """The look says a plain file, then a pipe or a link sits there. The open and the check after it hold."""
    import signal
    out = tmp_path / "out"
    out.mkdir()
    (out / "x").write_text("x\n")
    (tmp_path / "plain").write_bytes(MARK)
    (tmp_path / "real").write_bytes(MARK)
    real_lstat = os.lstat
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: real_lstat(tmp_path / "plain") if str(p).endswith(".gitignore")
                        else real_lstat(p, *a, **k))
    def hung(*_):
        raise AssertionError("seams opened the pipe and waited on it")
    old = signal.signal(signal.SIGALRM, hung)
    signal.alarm(10)
    try:
        os.mkfifo(out / ".gitignore")
        assert not cli._marked(out)
        (out / ".gitignore").unlink()
        os.mkfifo(out / ".gitignore")  # a pipe that already holds the mark's text
        keep = os.open(out / ".gitignore", os.O_RDWR)
        try:
            os.write(keep, MARK)
            assert not cli._marked(out)
        finally:
            os.close(keep)
        (out / ".gitignore").unlink()
        (out / ".gitignore").symlink_to(tmp_path / "real")
        assert not cli._marked(out)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def test_a_failed_close_is_a_refusal_not_a_crash(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    (out / ".gitignore").write_bytes(MARK)
    real_close = os.close
    def close(fd):
        real_close(fd)
        raise OSError(5, "EIO")
    monkeypatch.setattr(os, "close", close)
    assert cli._marked(out) is False
