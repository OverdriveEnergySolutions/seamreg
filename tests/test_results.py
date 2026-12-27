"""Half of an emoji in an agent's text costs no result, no report and no earlier finding (issue #24)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from seams import cli, merge, results

HALF = "bad \ud83d end"
BASE = {"title": "T", "kind": "vocabulary", "must_agree": "Same.", "consequence": "c", "risk": "high"}
COPIES = [{"path": "a.py"}, {"path": "b.py"}]


@pytest.fixture
def root(tmp_path):
    (tmp_path / "tests").mkdir()
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_text("N = []\n")
    (tmp_path / "tests/t.py").write_text("def test_x():\n    assert 1\n")
    return tmp_path


def registry(root, **extra):
    (root / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": [
        {"id": "s0", **BASE, "copies": COPIES, **extra}]}))


def saved(root):
    return json.loads((root / "seams.json").read_text())["seams"][0]


def agent_wrote(root, name, data):
    path = root / ".seams-scan" / name
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data))
    assert "\\ud83d" in path.read_text()


def text(root, name):
    return (root / ".seams-scan" / name).read_text(encoding="utf-8")


def review(**extra):
    return [{"id": "s0", **BASE, "copies": COPIES, "ties": [], "drift": None, **extra}]


def test_merge_keeps_drift_with_half_an_emoji(root):
    agent_wrote(root, "reviews/seam-review-p01.json", review(drift={"text": HALF}))
    assert cli.main(["merge", "--root", str(root), "--apply"]) == 0
    assert "bad \ufffd end" in text(root, "merge-report.md")
    assert saved(root)["drift"]["text"] == "bad \ufffd end"


def test_merge_keeps_earlier_private_findings(root):
    agent_wrote(root, "reviews/seam-review-p01.json", review(sensitive_finding=HALF))
    (root / ".seams-scan/private-findings.md").write_text("# Private\n\n## earlier\n\nkept detail\n")
    assert cli.main(["merge", "--root", str(root), "--apply"]) == 0
    private = text(root, "private-findings.md")
    assert "kept detail" in private and "bad \ufffd end" in private
    assert saved(root)["id"] == "s0"


def test_merge_keeps_a_copy_whose_file_name_is_not_utf8(root):
    name = os.fsdecode(b"caf\xe9.py")
    try:
        (root / name).write_text("N = []\n")
    except OSError:
        pytest.skip("this file system has no such names")
    path = root / ".seams-scan/reviews/seam-review-p01.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(review(copies=[{"path": "a.py"}, {"path": name}], consequence=HALF)))
    assert cli.main(["merge", "--root", str(root), "--apply"]) == 0
    assert [c["path"] for c in saved(root)["copies"]] == ["a.py", name]
    assert saved(root)["consequence"] == "bad \ufffd end"


def test_verify_keeps_the_drift_the_report_and_earlier_private_findings(root):
    registry(root)
    agent_wrote(root, "verify/results/s0.json",
                {"id": "s0", "agree": False, "drift": HALF, "checked": "both", "sensitive_finding": HALF})
    (root / ".seams-scan/verify/private-findings.md").write_text("# Private\n\n## earlier\n\nkept detail\n")
    assert cli.main(["verify", "--root", str(root), "--collect"]) == 0
    assert "**drift found**" in text(root, "verify/verify-report.md")
    private = text(root, "verify/private-findings.md")
    assert "kept detail" in private and "bad \ufffd end" in private
    assert "drift" in saved(root)


def test_tie_keeps_the_report(root):
    registry(root)
    agent_wrote(root, "tie/results/s0.json", {
        "id": "s0", "path": None, "test": None, "covers": "all", "note": None, "command": "x", "passes": False,
        "expected_failure": False, "mutations": [], "files_written": [], "reason": HALF})
    assert cli.main(["tie", "--root", str(root), "--collect"]) == 0
    assert "**not added**" in text(root, "tie/tie-report.md")


@pytest.mark.parametrize("command", [["triage"], ["verify"], ["tie", "s0"], ["rerate"], ["verdict"]])
@pytest.mark.parametrize("field", ["must_agree", "drift"])
def test_a_registry_that_holds_half_an_emoji_stops_no_command(root, command, field):
    # An earlier version of `seams verify --collect` could save one there.
    registry(root, **({"drift": {"text": HALF, "source": "reading", "seen": "2026-01-01"}} if field == "drift"
                      else {field: HALF}))
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    src = str(Path(cli.__file__).parents[1])
    run = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {src!r}); from seams import cli; "
                          "sys.exit(cli.main(sys.argv[1:]))", *command, "--root", str(root)], capture_output=True)
    assert run.returncode == 0, run.stderr
    written = list((root / ".seams-scan").rglob("*.md"))
    assert written and all(f.stat().st_size for f in written)


def test_a_path_with_half_an_emoji_never_becomes_a_wildcard(tmp_path):
    f = tmp_path / "r.json"
    f.write_text('[{"path": "a\\ud83d.py", "whole": "\\ud83d\\ude00", "\\ude00": 1.5}]')
    assert results.load(f) == [{"path": "a\ufffd.py", "whole": "\U0001f600", "\ufffd": 1.5}]


def test_a_result_nested_too_deeply_is_a_value_error(tmp_path):
    f = tmp_path / "r.json"
    f.write_text("[" * 200_000 + "]" * 200_000)
    with pytest.raises(ValueError):
        results.load(f)


def test_write_never_empties_a_file(tmp_path):
    f = tmp_path / "x.md"
    f.write_text("before")
    results.write(f, HALF)
    assert f.read_text() == "bad \\ud83d end"


def test_tie_saves_a_clean_note(root):
    registry(root)
    agent_wrote(root, "tie/results/s0.json", {
        "id": "s0", "path": "tests/t.py", "test": "test_x", "covers": "partial", "note": HALF, "command": "pytest",
        "passes": True, "expected_failure": False, "files_written": ["tests/t.py"], "reason": None,
        "mutations": [{"copy": "a.py", "change": "x", "failed": True}, {"copy": "b.py", "change": "y", "failed": True}]})
    assert cli.main(["tie", "--root", str(root), "--collect"]) == 0
    assert saved(root)["ties"][0]["note"] == "bad \ufffd end"


def test_a_gap_pass_on_a_registry_that_holds_half_an_emoji(root):
    registry(root, must_agree=HALF)
    marker = "# Keep in sync with {}.\n"
    (root / "a.py").write_text(marker.format("b.py"))
    (root / "b.py").write_text(marker.format("a.py"))
    assert cli.main(["scan", "--root", str(root)]) == 0
    assert cli.main(["split", "--gap", "--root", str(root)]) == 0
    assert any("bad \\ud83d end" in f.read_text() for f in (root / ".seams-scan/packets").glob("*.md"))


def test_the_private_file_is_never_emptied(tmp_path):
    f = tmp_path / "private.md"
    f.write_text("# P\n\n## earlier\n\nkept detail\n")
    merge.write_private(f, "# P\n\n", f"## new\n\n{HALF}\n")
    assert "kept detail" in f.read_text() and "## new" in f.read_text()
