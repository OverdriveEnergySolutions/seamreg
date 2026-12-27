"""The note generator: rules files or CLAUDE.md blocks, and the check that keeps them current."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from seams import check, cli

HIGH = {"id": "order-statuses", "title": "Order status names", "kind": "vocabulary",
        "must_agree": "Both lists hold the same names.",
        "copies": [{"path": "api/status.py"}, {"path": "web/src/status.ts"}],
        "consequence": "x", "risk": "high"}
LOW = {"id": "log-format", "title": "Log line format", "kind": "contract",
       "must_agree": "Both sides use the same log fields.",
       "copies": [{"path": "api/log.py"}, {"path": "web/src/*.ts"}], "consequence": "x", "risk": "low"}


@pytest.fixture
def repo(tmp_path):
    for f in ["api/status.py", "api/log.py", "web/src/status.ts", "web/src/log.ts"]:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x\n")
    return tmp_path


def registry(repo, notes, *seams):
    data = {"schema_version": 1, "seams": list(seams)}
    if notes:
        data["notes"] = notes
    (repo / "seams.json").write_text(json.dumps(data))
    return data


def notes(repo, capsys):
    code = check.main(["--root", str(repo), "--notes"])
    out = capsys.readouterr()
    return code, out.out + out.err


def plain(repo, capsys):
    code = check.main(["--root", str(repo)])
    out = capsys.readouterr()
    return code, out.out + out.err


# --- rules mode ------------------------------------------------------------------

def test_rules_mode_writes_one_rule_per_seam_scoped_to_its_copies(repo, capsys):
    registry(repo, "rules", HIGH, LOW)
    assert notes(repo, capsys)[0] == 0
    text = (repo / ".claude/rules/seams/order-statuses.md").read_text()
    assert text.startswith('---\npaths:\n  - "api/status.py"\n  - "web/src/status.ts"\n---\n')
    assert "other copies" in text and check.GENERATED in text
    assert (repo / ".claude/rules/seams/log-format.md").exists()  # every risk: a rule costs nothing until read


def test_rules_mode_deletes_generated_rules_it_no_longer_needs_but_never_hand_written_ones(repo, capsys):
    registry(repo, "rules", HIGH, LOW)
    notes(repo, capsys)
    own = repo / ".claude/rules/seams/mine.md"
    own.write_text("---\npaths:\n  - \"api/**\"\n---\nmy own rule\n")
    registry(repo, "rules", HIGH)
    notes(repo, capsys)
    assert not (repo / ".claude/rules/seams/log-format.md").exists()
    assert own.exists()


def test_plain_check_fails_when_notes_fall_behind(repo, capsys):
    registry(repo, "rules", HIGH)
    notes(repo, capsys)
    assert plain(repo, capsys)[0] == 0
    changed = dict(HIGH, must_agree="Both lists hold the same names, in the same order.")
    registry(repo, "rules", changed)
    code, out = plain(repo, capsys)
    assert code == 1 and "out of date" in out and "--notes" in out


def test_writing_notes_twice_changes_nothing(repo, capsys):
    registry(repo, "rules", HIGH, LOW)
    notes(repo, capsys)
    assert "0 file(s) changed" in notes(repo, capsys)[1]


def test_rules_path_with_a_quote_stays_valid_yaml():
    seam = dict(HIGH, copies=[{"path": 'a/b"c.py'}, {"path": "d.py"}])
    assert '  - "a/b\\"c.py"' in check._rule_text(seam, [c["path"] for c in seam["copies"]])


def test_ignored_rules_folder_warns_and_the_check_skips_it(repo, capsys):
    if not shutil.which("git"):
        pytest.skip("needs git")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text(".claude/\n")
    registry(repo, "rules", HIGH)
    code, out = notes(repo, capsys)
    assert code == 0 and "ignored by git" in out
    shutil.rmtree(repo / ".claude")  # a CI clone does not have ignored files
    assert plain(repo, capsys)[0] == 0


# --- claude-md mode ----------------------------------------------------------------

def test_claude_md_mode_uses_the_nearest_claude_md_and_skips_low_risk(repo, capsys):
    (repo / "api/CLAUDE.md").write_text("# API notes\n\nHand-written text.\n")
    registry(repo, "claude-md", HIGH, LOW)
    assert notes(repo, capsys)[0] == 0
    api = (repo / "api/CLAUDE.md").read_text()
    assert api.startswith("# API notes\n\nHand-written text.\n\n" + check.BLOCK_START)
    assert "**order-statuses** (high)" in api and "Here: `api/status.py`" in api
    assert "Elsewhere: `web/src/status.ts`" in api
    assert "log-format" not in api
    root = (repo / "CLAUDE.md").read_text()  # web has no CLAUDE.md, so its copy goes to the root one
    assert "**order-statuses**" in root and "Here: `web/src/status.ts`" in root


def test_claude_md_block_is_replaced_in_place(repo, capsys):
    (repo / "CLAUDE.md").write_text("top\n\n" + check.BLOCK_START + "\nSTALE-BLOCK-TEXT\n" + check.BLOCK_END + "\n\nbottom\n")
    registry(repo, "claude-md", HIGH)
    notes(repo, capsys)
    text = (repo / "CLAUDE.md").read_text()
    assert text.startswith("top\n\n" + check.BLOCK_START) and text.endswith(check.BLOCK_END + "\n\nbottom\n")
    assert "STALE-BLOCK-TEXT" not in text


@pytest.mark.parametrize("damaged", [
    "a\n" + check.BLOCK_START + "\nb\n",                                       # no end
    "a\n" + check.BLOCK_END + "\nb\n" + check.BLOCK_START + "\n",                # wrong order
    check.BLOCK_START + "\n" + check.BLOCK_START + "\n" + check.BLOCK_END + "\n",  # two starts
])
def test_damaged_markers_are_refused_and_the_file_is_untouched(repo, capsys, damaged):
    (repo / "CLAUDE.md").write_text(damaged)
    registry(repo, "claude-md", HIGH)
    code, out = notes(repo, capsys)
    assert code == 1 and "markers" in out
    assert (repo / "CLAUDE.md").read_text() == damaged


def test_a_block_with_no_seams_left_is_removed_and_the_text_around_it_kept(repo, capsys):
    (repo / "CLAUDE.md").write_text("top\n")
    registry(repo, "claude-md", HIGH)
    notes(repo, capsys)
    registry(repo, "claude-md", LOW)  # low risk: no CLAUDE.md entry
    notes(repo, capsys)
    assert (repo / "CLAUDE.md").read_text() == "top\n"


def test_removing_a_block_keeps_the_text_on_both_sides(repo, capsys):
    (repo / "CLAUDE.md").write_text("top\n\n" + check.BLOCK_START + "\nx\n" + check.BLOCK_END + "\n\nbottom\n")
    registry(repo, "claude-md", LOW)
    notes(repo, capsys)
    assert (repo / "CLAUDE.md").read_text() == "top\n\nbottom\n"


def test_bracket_folder_gets_its_own_claude_md(repo, capsys):
    (repo / "web/app/[id]").mkdir(parents=True)
    (repo / "web/app/[id]/page.tsx").write_text("x\n")
    (repo / "web/app/[id]/CLAUDE.md").write_text("route\n")
    registry(repo, "claude-md", dict(HIGH, copies=[{"path": "api/status.py"}, {"path": "web/app/[id]/page.tsx"}]))
    notes(repo, capsys)
    assert "`web/app/[id]/page.tsx`" in (repo / "web/app/[id]/CLAUDE.md").read_text()


def test_glob_copy_goes_to_the_claude_md_above_its_wildcard(repo, capsys):
    (repo / "web/CLAUDE.md").write_text("web\n")
    registry(repo, "claude-md", dict(LOW, risk="medium"))
    notes(repo, capsys)
    assert "`web/src/*.ts`" in (repo / "web/CLAUDE.md").read_text()


# --- switching and setup -------------------------------------------------------------

def test_switching_modes_cleans_up_the_old_notes(repo, capsys):
    (repo / "CLAUDE.md").write_text("top\n")
    registry(repo, "claude-md", HIGH)
    notes(repo, capsys)
    registry(repo, "rules", HIGH)
    notes(repo, capsys)
    assert (repo / "CLAUDE.md").read_text() == "top\n"
    assert (repo / ".claude/rules/seams/order-statuses.md").exists()


def test_notes_without_a_setting_explain_what_to_add(repo, capsys):
    registry(repo, None, HIGH)
    code, out = notes(repo, capsys)
    assert code == 2 and '"notes": "claude-md"' in out


def test_notes_refuse_a_registry_that_fails_the_check(repo, capsys):
    registry(repo, "rules", dict(HIGH, copies=[{"path": "api/status.py"}, {"path": "gone.py"}]))
    code, _ = notes(repo, capsys)
    assert code == 1 and not (repo / ".claude").exists()


def test_cli_notes_runs_the_checker(repo, capsys):
    registry(repo, "rules", HIGH)
    assert cli.main(["notes", "--root", str(repo)]) == 0
    assert (repo / ".claude/rules/seams/order-statuses.md").exists()


def test_the_copied_checker_writes_notes_alone(repo):
    registry(repo, "rules", HIGH)
    cli.main(["init", "--root", str(repo)])
    r = subprocess.run(["python3", "-I", cli.DEFAULT_CHECKER, "--notes"], cwd=repo,
                       capture_output=True, text=True, timeout=10)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (repo / ".claude/rules/seams/order-statuses.md").exists()


# --- other agents: Cursor, Copilot, AGENTS.md ------------------------------------------

def test_cursor_mode_writes_an_auto_attached_rule_per_seam(repo, capsys):
    registry(repo, "cursor", HIGH, LOW)
    assert notes(repo, capsys)[0] == 0
    text = (repo / ".cursor/rules/seams/order-statuses.mdc").read_text()
    # Cursor attaches a rule with globs and alwaysApply false when a matching file is in context.
    assert text.startswith('---\ndescription: "Seam order-statuses: Order status names"\n'
                           "globs: api/status.py,web/src/status.ts\nalwaysApply: false\n---\n")
    assert check.GENERATED in text
    assert (repo / ".cursor/rules/seams/log-format.mdc").exists()  # every risk, like rules


def test_copilot_mode_writes_a_path_specific_instruction_per_seam(repo, capsys):
    registry(repo, "copilot", HIGH)
    assert notes(repo, capsys)[0] == 0
    text = (repo / ".github/instructions/seams-order-statuses.instructions.md").read_text()
    assert text.startswith('---\napplyTo: "api/status.py,web/src/status.ts"\n---\n')


def test_copilot_cleanup_leaves_hand_written_instructions_alone(repo, capsys):
    mine = repo / ".github/instructions/seams-style.instructions.md"
    mine.parent.mkdir(parents=True)
    mine.write_text('---\napplyTo: "**"\n---\nDana wrote this.\n')
    registry(repo, "copilot", HIGH)
    notes(repo, capsys)
    registry(repo, "copilot", LOW)
    notes(repo, capsys)
    assert not (repo / ".github/instructions/seams-order-statuses.instructions.md").exists()
    assert mine.read_text().endswith("Dana wrote this.\n")


def test_a_path_with_a_comma_is_left_out_with_a_warning(repo, capsys):
    (repo / "api/a,b.py").write_text("x\n")
    registry(repo, ["rules", "cursor"], dict(HIGH, copies=[{"path": "api/a,b.py"}, {"path": "api/status.py"}]))
    code, out = notes(repo, capsys)
    assert code == 0 and "cannot name a path with a comma" in out
    assert "globs: api/status.py\n" in (repo / ".cursor/rules/seams/order-statuses.mdc").read_text()
    assert '"api/a,b.py"' in (repo / ".claude/rules/seams/order-statuses.md").read_text()  # rules take a list


def test_agents_md_mode_writes_blocks_like_claude_md(repo, capsys):
    (repo / "api/AGENTS.md").write_text("# API\n")
    registry(repo, "agents-md", HIGH, LOW)
    assert notes(repo, capsys)[0] == 0
    api = (repo / "api/AGENTS.md").read_text()
    assert api.startswith("# API\n\n" + check.BLOCK_START) and "order-statuses" in api
    assert "log-format" not in api  # low risk stays in the registry only
    assert "`web/src/status.ts`" in (repo / "AGENTS.md").read_text()  # no nearer AGENTS.md: the root
    assert not (repo / "CLAUDE.md").exists()


def test_a_list_writes_every_mode_and_dropping_one_removes_its_notes(repo, capsys):
    (repo / "CLAUDE.md").write_text("top\n")
    registry(repo, ["rules", "cursor", "copilot", "agents-md"], HIGH)
    assert notes(repo, capsys)[0] == 0
    for f in [".claude/rules/seams/order-statuses.md", ".cursor/rules/seams/order-statuses.mdc",
              ".github/instructions/seams-order-statuses.instructions.md", "AGENTS.md"]:
        assert (repo / f).exists(), f
    assert plain(repo, capsys)[0] == 0
    registry(repo, ["rules"], HIGH)
    assert plain(repo, capsys)[0] == 1  # the other notes are now stale
    notes(repo, capsys)
    assert not (repo / ".cursor/rules/seams/order-statuses.mdc").exists()
    assert not (repo / ".github/instructions/seams-order-statuses.instructions.md").exists()
    assert check.BLOCK_START not in (repo / "AGENTS.md").read_text()
    assert (repo / "CLAUDE.md").read_text() == "top\n"
    assert plain(repo, capsys)[0] == 0


def test_two_blocks_for_one_file_are_refused(repo, capsys):
    registry(repo, ["claude-md", "claude-md-high"], HIGH)
    code, out = plain(repo, capsys)
    assert code == 1 and "claude-md and claude-md-high both write the block in CLAUDE.md" in out


def test_an_unknown_mode_in_a_list_names_the_item(repo, capsys):
    registry(repo, ["rules", "windsurf"], HIGH)
    code, out = plain(repo, capsys)
    assert code == 1 and "seams.json.notes[1]: must be one of" in out


def test_a_claude_md_link_to_agents_md_is_left_alone(repo, capsys):
    (repo / "AGENTS.md").write_text("# Shared\n")
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    registry(repo, "agents-md", HIGH)
    code, out = notes(repo, capsys)
    assert code == 0, out
    assert check.BLOCK_START in (repo / "AGENTS.md").read_text()
    assert (repo / "CLAUDE.md").is_symlink()
    assert plain(repo, capsys)[0] == 0


def test_the_copied_checker_writes_every_mode_alone(repo):
    registry(repo, ["rules", "cursor", "copilot", "agents-md"], HIGH)
    cli.main(["init", "--root", str(repo)])
    r = subprocess.run(["python3", "-I", cli.DEFAULT_CHECKER, "--notes"], cwd=repo,
                       capture_output=True, text=True, timeout=10)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (repo / ".cursor/rules/seams/order-statuses.mdc").exists()


def test_a_note_and_a_lookup_say_when_the_copies_already_differ(repo, capsys):
    drifted = dict(HIGH, drift={"text": "web lacks 'returned'.", "source": "confirmed", "seen": "2026-11-15"})
    registry(repo, "rules", drifted)
    notes(repo, capsys)
    line = "known drift (confirmed, 2026-11-15): web lacks 'returned'."
    assert line in (repo / ".claude/rules/seams/order-statuses.md").read_text()
    check.main(["--root", str(repo), "--about", "status"])
    assert line in capsys.readouterr().out


def test_a_note_never_written_is_missing_not_out_of_date(repo, capsys):
    registry(repo, "rules", HIGH)
    code, out = plain(repo, capsys)
    assert code == 1 and "the note is missing" in out and "out of date" not in out


def test_notes_report_their_word_count(repo, capsys):
    registry(repo, ["rules", "agents-md"], HIGH)
    _, out = notes(repo, capsys)
    words = len((repo / ".claude/rules/seams/order-statuses.md").read_text().split())
    block = (repo / "AGENTS.md").read_text()
    words += len(block[block.index(check.BLOCK_START):block.index(check.BLOCK_END)].split())
    assert f"the notes hold {words} words in all" in out


def test_the_ignore_lines_share_rules_and_the_hook_file_and_nothing_else(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("\n".join(check.RULES_IGNORE_LINES) + "\n")
    def ignored(p):
        return subprocess.run(["git", "-C", str(tmp_path), "check-ignore", "-q", p]).returncode == 0
    assert not ignored(".claude/rules/seams/x.md") and not ignored(".claude/settings.json")
    assert ignored(".claude/settings.local.json") and ignored("sub/.claude/settings.json")


# --- another git repo inside this one ----------------------------------------------

def git(folder, *a):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "protocol.file.allow=always",
                    "-C", str(folder), *a], check=True, capture_output=True)


def committed(folder):
    git(folder, "init", "-q")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "x")


def repo_with_a_block(folder, name):
    folder.mkdir(parents=True)
    (folder / name).write_text(f"# Theirs\n\n{check.BLOCK_START}\ntheir seams\n{check.BLOCK_END}\n")
    committed(folder)
    return folder


BLOCK_FILES = pytest.mark.parametrize("mode, name", [("claude-md", "CLAUDE.md"), ("agents-md", "AGENTS.md")])


@BLOCK_FILES
@pytest.mark.parametrize("how", ["clone", "separate-git-dir", "no-notes-mode", "through-a-link"])
def test_the_block_of_a_repo_cloned_into_this_one_is_left_alone(repo, tmp_path_factory, capsys, mode, name, how):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", name)
    registry(repo, None if how == "no-notes-mode" else mode, HIGH)
    (repo / ".gitignore").write_text("refs/\n")
    notes(repo, capsys)
    committed(repo)
    extra = [f"--separate-git-dir={tmp_path_factory.mktemp('g') / 'git'}"] if how == "separate-git-dir" else []
    git(repo, "clone", "-q", *extra, str(theirs), "refs/other")
    if how == "through-a-link":
        (repo / "a-link").symlink_to("refs/other", target_is_directory=True)
    before = (repo / "refs/other" / name).read_bytes()
    assert plain(repo, capsys)[0] == 0
    code, out = notes(repo, capsys)
    assert code == (2 if how == "no-notes-mode" else 0) and "other" not in out
    assert (repo / "refs/other" / name).read_bytes() == before


@BLOCK_FILES
def test_a_copy_in_a_cloned_repo_puts_its_note_in_this_repo(repo, tmp_path_factory, capsys, mode, name):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", name)
    (theirs / "status.py").write_text("x\n")
    git(repo, "init", "-q")
    git(repo, "clone", "-q", str(theirs), "other")
    (repo / "other/status.py").write_text("x\n")
    before = (repo / "other" / name).read_bytes()
    registry(repo, mode, {**HIGH, "copies": [{"path": "api/status.py"}, {"path": "other/*.py"}]})
    assert notes(repo, capsys)[0] == 0 and plain(repo, capsys)[0] == 0
    assert "other/*.py" in (repo / name).read_text()
    assert (repo / "other" / name).read_bytes() == before


@BLOCK_FILES
@pytest.mark.parametrize("git_folder_inside", [False, True])
@pytest.mark.parametrize("root", [".", "app"])
def test_a_submodule_keeps_its_notes_checked(repo, tmp_path_factory, capsys, mode, name, git_folder_inside, root):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", name)
    root = repo / root
    root.mkdir(exist_ok=True)
    git(repo, "init", "-q")
    sub = root / "libs/their lib"
    if git_folder_inside:
        git(repo, "clone", "-q", str(theirs), str(sub))
    git(repo, "submodule", "add", str(theirs), sub.relative_to(repo).as_posix())
    assert (sub / ".git").is_dir() == git_folder_inside
    (sub / "status.py").write_text("x\n")
    (root / "status.py").write_text("x\n")
    registry(root, mode, {**HIGH, "copies": [{"path": "status.py"}, {"path": "libs/their lib/status.py"}]})
    code, out = plain(root, capsys)
    assert code == 1 and f"libs/their lib/{name}: the note is out of date" in out
    assert notes(root, capsys)[0] == 0 and plain(root, capsys)[0] == 0
    assert HIGH["must_agree"] in (sub / name).read_text() and "their seams" not in (sub / name).read_text()


def test_a_submodule_inside_a_submodule_is_this_repos_and_one_inside_a_clone_is_not(repo, tmp_path_factory):
    inner = repo_with_a_block(tmp_path_factory.mktemp("i") / "inner", "CLAUDE.md")
    outer = repo_with_a_block(tmp_path_factory.mktemp("o") / "outer", "CLAUDE.md")
    git(outer, "submodule", "add", str(inner), "deep")
    git(outer, "commit", "-qm", "sub")
    git(repo, "init", "-q")
    git(repo, "submodule", "add", str(outer), "lib")
    git(repo, "clone", "-q", str(outer), "clone")
    for d in ("lib", "clone"):
        git(repo / d, "submodule", "update", "--init")
    want = check.plan_notes({"schema_version": 1, "seams": []}, repo)[0]
    assert set(want) == {"lib/CLAUDE.md", "lib/deep/CLAUDE.md"}


@pytest.fixture
def with_submodule(repo, tmp_path_factory):
    def make(path):
        theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", "CLAUDE.md")
        git(repo, "init", "-q")
        git(repo, "submodule", "add", str(theirs), path)
        return repo
    return make


def test_a_submodule_counts_in_a_copy_of_the_repo_without_its_git_folder(with_submodule, capsys):
    root = with_submodule("lib")
    (root / "lib/status.py").write_text("x\n")
    registry(root, "claude-md", {**HIGH, "copies": [{"path": "api/status.py"}, {"path": "lib/status.py"}]})
    assert notes(root, capsys)[0] == 0 and HIGH["must_agree"] in (root / "lib/CLAUDE.md").read_text()
    shutil.rmtree(root / ".git")
    assert plain(root, capsys)[0] == 0


def noted_submodule(with_submodule, path="lib"):
    root = with_submodule(path)
    (root / path / "status.py").write_text("x\n")
    registry(root, "claude-md", {**HIGH, "copies": [{"path": "api/status.py"}, {"path": f"{path}/status.py"}]})
    assert check.main(["--root", str(root), "--notes"]) == 0
    assert HIGH["must_agree"] in (root / path / "CLAUDE.md").read_text()
    return root


@pytest.mark.parametrize("path", ["lib", "a#b", 'q"uote'])
def test_a_submodule_counts_without_a_readable_gitmodules(with_submodule, capsys, path):
    root = noted_submodule(with_submodule, path)
    (root / ".gitmodules").unlink()
    assert plain(root, capsys)[0] == 0


def test_a_copy_without_its_git_folder_inside_another_repo_keeps_its_submodules(with_submodule, tmp_path_factory, capsys):
    root = noted_submodule(with_submodule)
    mono = tmp_path_factory.mktemp("mono")
    git(mono, "init", "-q")
    shutil.copytree(root, mono / "app", ignore=lambda d, names: [".git"] if d == str(root) else [])
    assert plain(mono / "app", capsys)[0] == 0


def test_tracked_plain_files_are_this_repos_also_when_their_folder_has_a_git_folder(repo, capsys):
    (repo / "lib").mkdir()
    (repo / "lib/CLAUDE.md").write_text("# lib\n")
    (repo / "lib/status.py").write_text("x\n")
    registry(repo, "claude-md", {**HIGH, "copies": [{"path": "api/status.py"}, {"path": "lib/status.py"}]})
    assert notes(repo, capsys)[0] == 0
    committed(repo)
    git(repo / "lib", "init", "-q")
    assert plain(repo, capsys)[0] == 0


def test_an_empty_git_folder_is_not_a_repo(repo, capsys):
    git(repo, "init", "-q")
    (repo / "lib/.git").mkdir(parents=True)
    (repo / "lib/CLAUDE.md").write_text("# lib\n")
    (repo / "lib/status.py").write_text("x\n")
    registry(repo, "claude-md", {**HIGH, "copies": [{"path": "api/status.py"}, {"path": "lib/status.py"}]})
    assert notes(repo, capsys)[0] == 0
    assert HIGH["must_agree"] in (repo / "lib/CLAUDE.md").read_text()


def test_a_clone_where_a_removed_submodule_was_is_left_alone(with_submodule, tmp_path_factory, capsys):
    root = with_submodule("lib")
    git(root, "rm", "-q", "-f", "--cached", "lib")
    before = (root / "lib/CLAUDE.md").read_bytes()
    registry(root, "claude-md", HIGH)
    assert notes(root, capsys)[0] == 0
    assert (root / "lib/CLAUDE.md").read_bytes() == before


def test_a_clone_whose_name_is_a_pattern_does_not_match_a_tracked_folder(repo, tmp_path_factory, capsys):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", "CLAUDE.md")
    registry(repo, "claude-md", HIGH)
    committed(repo)
    git(repo, "clone", "-q", str(theirs), "ap*")
    assert notes(repo, capsys)[0] == 0
    assert "their seams" in (repo / "ap*/CLAUDE.md").read_text()


def test_clones_in_a_folder_that_is_no_git_repo_keep_their_notes(repo, tmp_path_factory, capsys):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", "CLAUDE.md")
    git(repo, "clone", "-q", str(theirs), "one")
    (repo / "one/status.py").write_text("x\n")
    registry(repo, "claude-md", {**HIGH, "copies": [{"path": "api/status.py"}, {"path": "one/status.py"}]})
    assert notes(repo, capsys)[0] == 0 and plain(repo, capsys)[0] == 0
    assert HIGH["must_agree"] in (repo / "one/CLAUDE.md").read_text()


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a folder this user cannot open")
def test_a_closed_folder_above_the_repo_does_not_stop_the_check(tmp_path, monkeypatch):
    root = tmp_path / "closed/repo"
    (root / "sub").mkdir(parents=True)
    (root / "sub/CLAUDE.md").write_text("# sub\n")
    monkeypatch.chdir(root)
    (tmp_path / "closed").chmod(0)
    try:
        assert check.plan_notes({"schema_version": 1, "seams": []}, Path("."))[1] == {}
    finally:
        (tmp_path / "closed").chmod(0o755)


def test_the_check_in_a_commit_hook_of_a_worktree_keeps_submodules(with_submodule, tmp_path_factory):
    root = noted_submodule(with_submodule, "libs/lib")
    git(root / "libs/lib", "add", "-A")
    git(root / "libs/lib", "commit", "-qm", "x")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "x")
    tree = tmp_path_factory.mktemp("w") / "tree"
    git(root, "worktree", "add", "-q", str(tree))
    git(tree, "submodule", "update", "--init", "--reference", str(root / "libs/lib"))
    shutil.copy(root / "libs/lib/CLAUDE.md", tree / "libs/lib/CLAUDE.md")
    shutil.copy(root / "libs/lib/status.py", tree / "libs/lib/status.py")
    hook = root / ".git/hooks/pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{check.__file__}" --root .\n')
    hook.chmod(0o755)
    (tree / "new").write_text("x\n")
    git(tree, "add", "new")
    run = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(tree), "commit", "-qm", "y"],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize("registry_tracked", [False, True])
def test_a_repo_above_the_root_counts_only_when_it_tracks_something_there(tmp_path_factory, capsys, registry_tracked):
    home = tmp_path_factory.mktemp("home")
    root = home / "work"
    (root / "api").mkdir(parents=True)
    (root / "api/status.py").write_text("x\n")
    registry(root, "claude-md", {**HIGH, "copies": [{"path": "api/status.py"}, {"path": "one/status.py"}]})
    (home / ".bashrc").write_text("x\n")
    git(home, "init", "-q")
    git(home, "add", ".bashrc", *(["work"] if registry_tracked else []))
    one = repo_with_a_block(root / "one", "CLAUDE.md")
    (one / "status.py").write_text("x\n")
    assert notes(root, capsys)[0] == 0 and plain(root, capsys)[0] == 0
    assert ("their seams" in (one / "CLAUDE.md").read_text()) == registry_tracked


def test_a_root_that_is_itself_an_untracked_clone_keeps_its_notes(repo, tmp_path_factory, capsys):
    outer = tmp_path_factory.mktemp("outer")
    git(outer, "init", "-q")
    root = outer / "clone"
    shutil.copytree(repo, root)
    (root / "api/CLAUDE.md").write_text("# api\n")
    committed(root)
    registry(root, "claude-md", HIGH)
    assert notes(root, capsys)[0] == 0
    assert HIGH["must_agree"] in (root / "api/CLAUDE.md").read_text()


def test_the_word_count_leaves_out_a_clones_block(repo, tmp_path_factory):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", "CLAUDE.md")
    git(repo, "init", "-q")
    git(repo, "clone", "-q", str(theirs), "other")
    assert check.note_words({"schema_version": 1, "seams": []}, repo) == 0


@pytest.mark.parametrize("root", [".", "app"])
def test_the_stop_hook_names_notes_made_stale_by_a_submodule(repo, tmp_path_factory, capsys, root):
    theirs = repo_with_a_block(tmp_path_factory.mktemp("o") / "theirs", "CLAUDE.md")
    top, root = repo, repo / root
    root.mkdir(exist_ok=True)
    (root / "status.py").write_text("x\n")
    (theirs / "status.py").write_text("x\n")
    committed(theirs)
    git(top, "init", "-q")
    registry(root, "claude-md", {**HIGH, "copies": [{"path": "status.py"}, {"path": "lib/status.py"}]})
    git(top, "add", "-A")
    git(top, "clone", "-q", str(theirs), str(root / "lib"))
    assert notes(root, capsys)[0] == 0
    git(top, "add", "--", ".", ":!" + (root / "lib").relative_to(top).as_posix())
    git(top, "commit", "-qm", "x")
    payload = json.dumps({"cwd": str(root)})
    assert "out of date" not in json.dumps(check.run_stop_hook(payload, root))
    git(top, "submodule", "add", str(theirs), (root / "lib").relative_to(top).as_posix())
    assert "lib/CLAUDE.md: the note is out of date" in check.run_stop_hook(payload, root)["reason"]
