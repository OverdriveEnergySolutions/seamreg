"""seams can run in a folder somebody else made. Its git config must not run a command, and no message may send a
person to a script in it."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from seams import check, verdict
from seams.scan import cochange, inventory

CHECKER = Path(check.__file__).read_text(encoding="utf-8")


def git(folder, *a, **kw):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(folder), *a],
                          capture_output=True, **kw)


def committed(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sub").mkdir(exist_ok=True)
    (folder / "sub/a.txt").write_text("x\n")
    for a in (["init", "-q"], ["config", "uploadpack.allowFilter", "true"], ["add", "-A"], ["commit", "-qm", "x"]):
        git(folder, *a, check=True)
    return folder


@pytest.fixture
def lacks_objects(tmp_path):
    """A clone without its folder objects, whose config names a command for the fetch that would get them."""
    source, root, proof = committed(tmp_path / "source"), tmp_path / "root", tmp_path / "RAN"
    git(tmp_path, "clone", "-q", "--no-checkout", "--filter=tree:0", source.as_uri(), str(root), check=True)
    command = tmp_path / "command.sh"
    command.write_text(f'#!/bin/sh\ntouch "{proof}"\nexit 1\n')
    command.chmod(0o755)
    git(root, "config", "remote.origin.uploadpack", str(command), check=True)
    return root, proof


def test_history_does_not_run_the_command_a_repos_config_names(lacks_objects, capsys):
    root, proof = lacks_objects
    assert cochange.history(root) == []
    assert "git could not read the history" in capsys.readouterr().err
    assert not proof.exists()
    git(root, "log", "--name-only")
    assert proof.exists(), "plain git runs it, so this setup would show a hole"


def test_no_listing_command_lets_git_fetch(tmp_path, monkeypatch):
    root = committed(tmp_path / "r")
    real, seen = subprocess.run, []

    def run(cmd, *a, **kw):
        seen.append((next(c for c in cmd if c in ("check-ignore", "ls-files", "log")), kw.get("env") or {}))
        return real(cmd, *a, **kw)
    monkeypatch.setattr(subprocess, "run", run)
    check._ignored(root, "a.txt")
    check._is_tracked(root, "sub/a.txt")
    inventory._git_files(root)
    verdict._refuse_tracked(root / ".seams-scan/verdict", root)
    cochange.history(root)
    assert [c for c, _ in seen] == ["check-ignore", "ls-files", "ls-files", "ls-files", "ls-files", "log"]
    assert all(env.get("GIT_ALLOW_PROTOCOL") == "" and env.get("GIT_NO_LAZY_FETCH") == "1" for _, env in seen)


@pytest.mark.parametrize("how", ["clone", "git-file", "ignored", "unpacked", "git-fails"])
def test_no_message_names_a_checker_from_somebody_elses_folder(tmp_path, capsys, how):
    root, other = committed(tmp_path / "r"), tmp_path / "r/refs/other"
    (other / "tools").mkdir(parents=True)
    (other / "tools/a.py").write_text(CHECKER, encoding="utf-8")
    if how == "clone":
        git(other, "init", "-q", check=True)
    elif how == "git-file":
        (other / ".git").write_text("gitdir: elsewhere\n")
    elif how == "ignored":
        (root / ".gitignore").write_text("refs/\n")
    elif how == "git-fails":
        (root / ".git/index").write_bytes(b"broken")
    (root / "b.txt").write_text("x\n")
    (root / "seams.json").write_text(json.dumps({"schema_version": 1, "notes": "rules", "seams": [
        {"id": "s", "title": "S", "kind": "mirror", "must_agree": "Same.", "consequence": "c", "risk": "high",
         "copies": [{"path": "sub/a.txt"}, {"path": "b.txt"}]}]}))
    assert check.find_copy(root) is None
    assert check.main(["--root", str(root)]) == 1
    said = capsys.readouterr().out
    assert "the note is missing. Run seams notes" in said and "refs/other" not in said
    (root / "tools").mkdir()
    (root / "tools/own.py").write_text(CHECKER, encoding="utf-8")
    if how != "git-fails":
        git(root, "add", "tools/own.py", check=True)
        assert check.find_copy(root) == "tools/own.py"


def test_history_does_not_run_the_program_a_repos_config_names_for_signatures(tmp_path):
    root, proof = committed(tmp_path / "r"), tmp_path / "RAN"
    program = tmp_path / "program.sh"
    program.write_text(f'#!/bin/sh\ntouch "{proof}"\nexit 1\n')
    program.chmod(0o755)
    raw = git(root, "cat-file", "commit", "HEAD", check=True).stdout
    head, message = raw.split(b"\n\n", 1)
    signature = b"\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----\n\n"
    signed = git(root, "hash-object", "-t", "commit", "-w", "--stdin", input=head + signature + message, check=True)
    git(root, "update-ref", "HEAD", signed.stdout.decode().strip(), check=True)
    git(root, "config", "log.showSignature", "true", check=True)
    git(root, "config", "gpg.program", str(program), check=True)
    assert cochange.history(root) == [{"sub/a.txt"}]
    assert not proof.exists()
    git(root, "log", "--name-only")
    assert proof.exists(), "plain git runs it, so this setup would show a hole"


def test_history_is_quiet_without_commits_or_a_repo(tmp_path, capsys):
    (tmp_path / "plain").mkdir()
    (tmp_path / "empty").mkdir()
    git(tmp_path / "empty", "init", "-q", check=True)
    assert cochange.history(tmp_path / "plain") == cochange.history(tmp_path / "empty") == []
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("blobs", ["missing", "present"])
def test_a_scan_says_when_git_cannot_read_an_ignore_file(tmp_path, capsys, blobs):
    source, root = committed(tmp_path / "source"), tmp_path / "root"
    (source / ".gitignore").write_text("secret/\n")
    git(source, "add", "-A", check=True)
    git(source, "commit", "-qm", "y", check=True)
    partial = ["--filter=blob:none"] if blobs == "missing" else []
    git(tmp_path, "clone", "-q", "--no-checkout", *partial, source.as_uri(), str(root), check=True)
    git(root, "sparse-checkout", "set", "--no-cone", "/sub/", check=True)
    git(root, "checkout", "-q", check=True)
    assert (root / "sub/a.txt").exists() and not (root / ".gitignore").exists()
    inventory._git_files(root)
    assert ("could not read 1 .gitignore file(s), such as '.gitignore'" in capsys.readouterr().err) == (blobs == "missing")


def test_a_scan_is_quiet_about_an_ignore_file_of_a_folder_that_is_not_here(tmp_path, capsys):
    source, root = committed(tmp_path / "source"), tmp_path / "root"
    (source / "other").mkdir()
    (source / "other/.gitignore").write_text("only here/\n")
    git(source, "add", "-A", check=True)
    git(source, "commit", "-qm", "y", check=True)
    git(tmp_path, "clone", "-q", "--no-checkout", "--filter=blob:none", source.as_uri(), str(root), check=True)
    git(root, "sparse-checkout", "set", "--cone", "sub", check=True)
    git(root, "checkout", "-q", check=True)
    assert (root / "sub/a.txt").exists() and not (root / "other").exists()
    inventory._git_files(root)
    assert capsys.readouterr().err == ""


def test_a_scan_says_when_git_cannot_list_the_files(tmp_path, capsys):
    (tmp_path / "plain").mkdir()
    assert inventory._git_files(tmp_path / "plain") is None
    assert capsys.readouterr().err == ""
    root = committed(tmp_path / "r")
    (root / ".git/index").write_bytes(b"broken")
    for folder in (root, root / "sub"):
        assert inventory._git_files(folder) is None
        assert capsys.readouterr().err.count("git could not list the files") == 1


def checker_at(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CHECKER, encoding="utf-8")


def test_a_clone_in_an_unpacked_folder_is_not_named(tmp_path):
    checker_at(tmp_path / "refs/other/a.py")
    assert check.find_copy(tmp_path) == "refs/other/a.py"
    git(tmp_path / "refs/other", "init", "-q", check=True)
    assert check.find_copy(tmp_path) is None


def test_a_clone_at_the_usual_place_is_not_named(tmp_path):
    root = committed(tmp_path / "r")
    checker_at(root / "scripts/seams_check.py")
    assert check._me(root) == "scripts/seams_check.py"
    git(root / "scripts", "init", "-q", check=True)
    assert check._me(root) is None


def test_no_checker_is_named_in_a_package_when_git_fails(tmp_path):
    root = committed(tmp_path / "r")
    (root / ".git/index").write_bytes(b"broken")
    checker_at(root / "pkg/refs/a.py")
    assert check.find_copy(root / "pkg") is None


def test_a_name_with_brackets_is_not_a_pattern(tmp_path):
    root = committed(tmp_path / "r")
    checker_at(root / "tools/[a].py")
    (root / "tools/a.py").write_text("x = 1\n")
    git(root, "add", "tools/a.py", check=True)
    assert check.find_copy(root) is None


def test_a_tracked_checker_behind_a_folder_link_is_named_by_its_real_path(tmp_path):
    root = committed(tmp_path / "r")
    checker_at(root / "tools/c.py")
    (root / "bin").symlink_to("tools")
    git(root, "add", "-A", check=True)
    assert check.find_copy(root) == "tools/c.py"


def test_the_markdown_report_names_no_checker_that_is_not_there(tmp_path, capsys, monkeypatch):
    root = committed(tmp_path / "r")
    (root / "b.txt").write_text("x\n")
    (root / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": [
        {"id": "s", "title": "S", "kind": "mirror", "must_agree": "Same.", "consequence": "c", "risk": "high",
         "copies": [{"path": "sub/a.txt"}, {"path": "b.txt"}]}]}))
    checker_at(root / "tools/other.py")
    git(root, "add", "-A", check=True)
    assert check._me(root) == "tools/other.py"  # a pull request can add a checker: a comment does not name it
    monkeypatch.chdir(root)
    monkeypatch.setattr(check, "COMMENT_LIMIT", 0)  # so that the seam does not fit, and the report names a command
    assert check.main(["--root", str(root), "--changed", "b.txt", "--markdown"]) == 0
    assert "Run `seams check --changed ...` to see them all" in capsys.readouterr().out
    own = root / "tools/a`b.py"  # the copy that runs names itself, also when --root is a folder below it
    own.write_text(CHECKER.replace("COMMENT_LIMIT - 500", "0"), encoding="utf-8")
    (root / "sub/seams.json").write_text((root / "seams.json").read_text().replace("sub/a.txt", "a.txt"))
    (root / "sub/b.txt").write_text("x\n")
    said = subprocess.run([sys.executable, str(own), "--root", "sub", "--changed", "b.txt", "--markdown"], cwd=root,
                          capture_output=True, text=True).stdout
    assert "Run ``python3 'tools/a`b.py' --changed ...`` to see them all" in said
