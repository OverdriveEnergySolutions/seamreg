"""Risk re-rating: packets of recorded seams for a stronger model, and the collect step."""
from __future__ import annotations

import json

import pytest

from seams import cli, rerate


def seam(i, risk="low"):
    return {"id": f"s{i}", "title": f"S{i}", "kind": "vocabulary", "must_agree": "Same.", "risk": risk,
            "consequence": "c", "copies": [{"path": "a.py"}, {"path": "b.py"}]}


def repo(tmp_path, n=3):
    for f in ("a.py", "b.py"):
        (tmp_path / f).write_text("x\n")
    (tmp_path / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": [seam(i) for i in range(n)]}))
    return tmp_path


def test_packets_hold_every_seam_with_its_current_risk(tmp_path, capsys):
    root = repo(tmp_path, 35)
    assert cli.main(["rerate", "--root", str(root)]) == 0
    packets = sorted((root / ".seams-scan/rerate/packets").glob("*.md"))
    assert [p.name for p in packets] == ["rr-01.md", "rr-02.md"]
    text = packets[1].read_text()
    assert "Current risk: **low**" in text and "rerate/results/rr-02.json" in text and "brief.md" in text
    assert (root / ".seams-scan/rerate/brief.md").read_text().startswith("# Risk re-rating brief")


def test_collect_writes_new_risks_and_reports_each_change(tmp_path, capsys):
    root = repo(tmp_path)
    cli.main(["rerate", "--root", str(root)])
    (root / ".seams-scan/rerate/results/rr-01.json").write_text(json.dumps([
        {"id": "s0", "risk": "high", "reason": "Sign-in skips a check."},
        {"id": "s1", "risk": "low", "reason": "Cosmetic."},
        {"id": "nope", "risk": "high"}, {"id": "s2", "risk": "severe"}]))
    assert cli.main(["rerate", "--root", str(root), "--collect"]) == 0
    risks = {s["id"]: s["risk"] for s in json.loads((root / "seams.json").read_text())["seams"]}
    assert risks == {"s0": "high", "s1": "low", "s2": "low"}
    report = (root / ".seams-scan/rerate/rerate-report.md").read_text()
    assert "`s0`: low to **high**. Sign-in skips a check." in report and "unknown id or risk" in report
    assert "1 raised" in capsys.readouterr().out


def test_ids_limits_the_packets_to_the_named_seams(tmp_path, capsys):
    root = repo(tmp_path, 5)
    assert cli.main(["rerate", "--root", str(root), "--ids", "s1,s3"]) == 0
    [packet] = (root / ".seams-scan/rerate/packets").glob("*.md")
    text = packet.read_text()
    assert "## Seams (2)" in text and "`s1`" in text and "`s3`" in text and "`s0`" not in text


def test_ids_naming_no_recorded_seam_is_an_error(tmp_path, capsys):
    root = repo(tmp_path, 2)
    assert cli.main(["rerate", "--root", str(root), "--ids", "nope"]) == 2
    assert "nope" in capsys.readouterr().err


def test_an_id_that_is_a_list_is_skipped_and_the_other_rows_count(tmp_path, capsys):
    root = repo(tmp_path)
    cli.main(["rerate", "--root", str(root)])
    (root / ".seams-scan/rerate/results/rr-01.json").write_text(json.dumps([
        {"id": "s0", "risk": "high", "reason": "r"}, {"id": ["s1"], "risk": "high"}, {"id": "s2", "risk": "high"}]))
    assert cli.main(["rerate", "--root", str(root), "--collect"]) == 0
    assert "2 seams rated" in capsys.readouterr().out
    risks = {s["id"]: s["risk"] for s in json.loads((root / "seams.json").read_text())["seams"]}
    assert risks == {"s0": "high", "s1": "low", "s2": "high"}
    report = (root / ".seams-scan/rerate/rerate-report.md").read_text()
    assert 'unknown id or risk: {"id": ["s1"]' in report
    assert "Not rated (1), risk unchanged: `s1`\n" in report


@pytest.mark.parametrize("reason", [{"reason": None}, {"reason": ["x"]}, {}])
def test_a_changed_risk_with_no_reason_text_is_kept(tmp_path, capsys, reason):
    root = repo(tmp_path)
    cli.main(["rerate", "--root", str(root)])
    (root / ".seams-scan/rerate/results/rr-01.json").write_text(json.dumps([
        {"id": "s0", "risk": "high", **reason}, {"id": "s1", "risk": "high", "reason": "r"}]))
    assert cli.main(["rerate", "--root", str(root), "--collect"]) == 0
    risks = {s["id"]: s["risk"] for s in json.loads((root / "seams.json").read_text())["seams"]}
    assert risks == {"s0": "high", "s1": "high", "s2": "low"}
    assert "`s0`: low to **high**. (no reason given)" in (root / ".seams-scan/rerate/rerate-report.md").read_text()


def test_half_an_emoji_in_a_reason_does_not_lose_the_report(tmp_path, capsys):
    root = repo(tmp_path)
    cli.main(["rerate", "--root", str(root)])
    (root / ".seams-scan/rerate/results/rr-01.json").write_text(
        '[{"id": "s0", "risk": "high", "reason": "bad \\ud83d end"}, {"id": "s1", "risk": "high", "reason": "fine"}]')
    assert cli.main(["rerate", "--root", str(root), "--collect"]) == 0
    report = (root / ".seams-scan/rerate/rerate-report.md").read_text(encoding="utf-8")
    assert "`s0`: low to **high**. bad ? end" in report and "`s1`: low to **high**. fine" in report


@pytest.mark.parametrize("text", ['[{"id": ["s0"], "risk": "high"}, {"id": ["s1"], "risk": "high"}]', "[]", "{}", "not json"])
def test_results_with_no_usable_row_are_an_error_and_change_nothing(tmp_path, capsys, text):
    root = repo(tmp_path)
    cli.main(["rerate", "--root", str(root)])
    result = root / ".seams-scan/rerate/results/rr-01.json"
    result.write_text(text)
    registry = root / "seams.json"
    registry.write_text(json.dumps(json.loads(registry.read_text()), indent=4))
    before = registry.read_bytes()
    assert cli.main(["rerate", "--root", str(root), "--collect"]) == 1
    said = capsys.readouterr()
    assert "no row in 1 result file(s) could be used" in said.err and "seams rated" not in said.out
    assert registry.read_bytes() == before and result.read_text() == text
    assert "`s0`, `s1`, `s2`" in (root / ".seams-scan/rerate/rerate-report.md").read_text()
