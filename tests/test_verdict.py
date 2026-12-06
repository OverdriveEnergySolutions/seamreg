"""Verdicts: packets of recorded seams for a guard or collapse verdict, and the collect step."""
from __future__ import annotations

import json

from seams import cli, verdict


def seam(i, paths=("a.py", "b.py"), **extra):
    return {"id": f"s{i}", "title": f"S{i}", "kind": "vocabulary", "must_agree": "Same.", "risk": "low",
            "consequence": "c", "copies": [{"path": p} for p in paths], **extra}


def repo(tmp_path, seams):
    for f in ("a.py", "b.py", "c.ts", "README.md"):
        (tmp_path / f).write_text("x\n")
    (tmp_path / "seams.json").write_text(json.dumps({"schema_version": 1, "seams": seams}))
    return tmp_path


def collapse(sid, **over):
    row = {"id": sid, "verdict": "collapse", "collapse_by": "import", "target": "a.py", "target_exists": True,
           "touches": ["a.py", "b.py"], "reversible": "easy", "reason": "One package."}
    return {**row, **over}


def test_copy_types_tell_one_language_from_mixed():
    assert verdict.copy_types(seam(1, ("a.py", "b.py")))[1] is True
    assert verdict.copy_types(seam(1, ("a.ts", "b.tsx", "c.vue")))[1] is True
    assert verdict.copy_types(seam(1, ("a.py", "c.ts")))[1] is False
    assert verdict.copy_types(seam(1, ("app/x.rb", "app/views/x.html.erb")))[1] is True  # a server template
    kinds, one = verdict.copy_types(seam(1, ("a.py", "README.md")))
    assert not one and kinds == {"Python": 1, ".md file": 1}


def test_packets_hold_every_seam_with_its_copy_types(tmp_path, capsys):
    root = repo(tmp_path, [seam(i) for i in range(20)] + [seam(99, ("a.py", "c.ts"), intentional_differences="On purpose.")])
    assert cli.main(["verdict", "--root", str(root)]) == 0
    packets = sorted((root / ".seams-scan/verdict/packets").glob("*.md"))
    assert [p.name for p in packets] == ["vd-01.md", "vd-02.md"]
    text = "\n".join(p.read_text() for p in packets)
    assert text.count("### ") == 21
    assert "Python (2). All code in one language." in text
    assert "JavaScript (1), Python (1). Not all code in one language" in text
    assert "Deliberate differences: On purpose." in text
    assert (root / ".seams-scan/verdict/brief.md").read_text().startswith("# Verdict brief")
    assert "seam-verdict-rater" in capsys.readouterr().out


def test_collect_keeps_sound_rows_and_never_touches_the_registry(tmp_path, capsys):
    root = repo(tmp_path, [seam(1), seam(2), seam(3, ("a.py", "c.ts")), seam(4)])
    before = (root / "seams.json").read_bytes()
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps([
        collapse("s1"),
        {"id": "s2", "verdict": "guard", "reason": "Two programs.", "target": "ignored"},
        collapse("s3"),
        collapse("s4", target=""),
        {"id": "nope", "verdict": "guard", "reason": "x"},
    ]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    assert (root / "seams.json").read_bytes() == before
    out = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    rows = {r["id"]: r for r in out["verdicts"]}
    assert set(rows) == {"s1", "s2", "s3"}
    assert rows["s2"] == {"id": "s2", "verdict": "guard", "reason": "Two programs.", "one_language": True}
    assert rows["s1"]["one_language"] is True and rows["s3"]["one_language"] is False
    report = (root / ".seams-scan/verdict/verdict-report.md").read_text()
    assert "3 seams have a verdict: 1 guard, 2 collapse." in report
    assert "one import cannot serve every copy" in report  # s3: import across languages is flagged
    assert "a collapse needs a target" in report and "unknown id" in report
    assert "No verdict (1): `s4`" in report
    assert "2 collapse (2 easy to undo)" in capsys.readouterr().out


def test_problem_names_each_missing_collapse_field():
    assert verdict.problem(collapse("s1")) is None
    assert "collapse_by" in verdict.problem(collapse("s1", collapse_by="merge"))
    assert "target_exists" in verdict.problem(collapse("s1", target_exists="yes"))
    assert "touches" in verdict.problem(collapse("s1", touches=[]))
    assert "reversible" in verdict.problem(collapse("s1", reversible="maybe"))
    assert "reason" in verdict.problem({"id": "s1", "verdict": "guard"})
    assert "verdict must be" in verdict.problem({"id": "s1", "verdict": "keep", "reason": "r"})


def test_ids_limit_the_packets(tmp_path):
    root = repo(tmp_path, [seam(i) for i in range(4)])
    assert cli.main(["verdict", "--root", str(root), "--ids", "s1,s3"]) == 0
    [packet] = (root / ".seams-scan/verdict/packets").glob("*.md")
    assert "`s1`" in packet.read_text() and "`s2`" not in packet.read_text()
    assert cli.main(["verdict", "--root", str(root), "--ids", "nope"]) == 2


def test_brief_example_matches_what_collect_accepts():
    brief = verdict.BRIEF.read_text()
    example = json.loads(brief.split("```json", 1)[1].split("```", 1)[0])
    assert [verdict.problem(r) for r in example] == [None] * len(example)
    by_verdict = {r["verdict"]: r for r in example}
    assert set(by_verdict) == set(verdict.VERDICTS)
    assert set(by_verdict["collapse"]) == set(verdict.FIELDS)
    assert set(by_verdict["guard"]) == set(verdict.GUARD_FIELDS)
