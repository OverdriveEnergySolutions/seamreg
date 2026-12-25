"""Ties for this repo's own seams. Each test is named in seams.json."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from seams import check, cli

ROOT = Path(__file__).resolve().parents[1]


def test_own_registry_is_true():
    assert check.check(check.load(ROOT / "seams.json"), ROOT) == []


def test_committed_schema_matches_generated():
    committed = json.loads((ROOT / "schema/seams.schema.json").read_text())
    assert committed == check.SCHEMA, "run: seams schema --write schema/seams.schema.json"


def test_versions_agree():
    pyproject = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M)
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())["version"]
    newest = re.search(r"^## (.+)$", (ROOT / "CHANGELOG.md").read_text(), re.M)
    assert pyproject.group(1) == plugin == check.__version__ == newest.group(1)


def _copies(seam_id):
    seams = json.loads((ROOT / "seams.json").read_text())["seams"]
    return [c["path"] for s in seams if s["id"] == seam_id for c in s["copies"]]


def test_documented_commands_exist():
    parser = cli.build_parser()
    real = set(parser._subparsers._group_actions[0].choices)
    docs = [path for path in _copies("documented-commands") if path != "src/seams/cli.py"]
    assert docs
    for doc in docs:
        named = set(re.findall(r"`seams\s+([a-z]+(?:-[a-z]+)*)", (ROOT / doc).read_text()))  # looked-at
        assert named, f"{doc} names no command"
        assert named <= real, f"{doc} names commands that do not exist: {named - real}"


def test_agent_instructions_are_short_and_shared():
    """CLAUDE.md loads into every agent session, so it stays short. Other agents read it as AGENTS.md."""
    lines = len((ROOT / "CLAUDE.md").read_text().splitlines())
    assert lines <= 50, f"CLAUDE.md has {lines} lines. Cut it to 50: do not raise the cap to fit a change"
    assert os.path.islink(ROOT / "AGENTS.md"), "AGENTS.md must be a link to CLAUDE.md"
    assert os.readlink(ROOT / "AGENTS.md") == "CLAUDE.md"


def test_verify_commands_match_ci():
    ci = (ROOT / ".github/workflows/ci.yml").read_text()
    runs = re.findall(r"^ +(?:- )?run: (.+)$", ci, re.M)
    assert runs == ["|", "uv pip install -e . pytest", "python --version && pytest -q",
                    "python src/seams/check.py"], "CI's steps changed: update CLAUDE.md, CONTRIBUTING.md and this list"
    for doc in ("CLAUDE.md", "CONTRIBUTING.md"):
        commands = {line.split("#")[0].strip() for line in (ROOT / doc).read_text().splitlines()}
        assert {"uv run pytest -q", "uv run python src/seams/check.py"} <= commands, f"{doc} misses a check CI runs"


def test_decision_index_matches_records():
    folder = ROOT / "docs/decisions"
    want = {"In force": [], "Superseded": []}
    for record in sorted(folder.glob("*.md")):
        if record.name in ("README.md", "0000-template.md"):
            continue
        status = re.search(r"^Status: (accepted|superseded by \d{4})$", record.read_text(), re.M)
        assert status, f"{record.name}: write its Status as 'accepted' or 'superseded by NNNN'"
        want["In force" if status.group(1) == "accepted" else "Superseded"].append(record.name)
    index = (folder / "README.md").read_text()
    for heading, names in want.items():
        section = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", index, re.M | re.S)
        assert section, f"the index has no '## {heading}' heading"
        listed = re.findall(r"^- \[\d{4}\]\(([^)]+)\)", section.group(1), re.M)
        assert sorted(listed) == names, f"the index and the records disagree on what is under {heading}"


def test_no_copy_says_a_run_stops_at_its_estimate():
    copies = _copies("spend-not-capped")
    assert copies
    for path in copies:
        text = re.sub(r"[\s#>]+", " ", (ROOT / path).read_text())  # a wrapped comment or quote reads as one line
        assert "stops and asks when it reaches its estimate" not in text, path
