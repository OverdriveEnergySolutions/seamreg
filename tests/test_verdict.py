"""Verdicts: packets of recorded seams for a guard or collapse verdict, and the collect step."""
from __future__ import annotations

import json
import os
import subprocess

import pytest

from seams import check, cli, verdict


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


def test_copy_types_tell_one_language_from_mixed(tmp_path):
    def one(*paths):
        return verdict.copy_types(seam(1, paths), check.Repo(tmp_path))[1]
    assert one("a.py", "b.py") and one("a.ts", "b.tsx", "c.vue")
    assert one("app/x.rb", "app/views/x.html.erb")  # a server template
    assert one("src/p.h", "src/p.cpp") and one("a.m", "b.h")  # one header serves both
    assert one("a.lua", "b.lua") and one("a.pl", "b.pm") and one("a.R", "b.r") and one("a.sh", "b.zsh")
    assert one("a.astro", "b.astro") and one("Cart.cs", "Cart.razor") and one("a.php", "b.twig")
    assert one("a.py", "c.ts") is False and one("a.sql", "b.sql") is False
    assert one("a.nix", "b.nix") is None and one("a.py", "run") is None  # unknown: the packet makes no claim
    assert one("a.py", "c.ts", "run") is False
    kinds, same = verdict.copy_types(seam(1, ("a.py", "README.md")), check.Repo(tmp_path))
    assert not same and kinds == {"Python": 1, ".md file": 1}


def test_a_glob_copy_is_what_its_files_are(tmp_path):
    (tmp_path / "handlers").mkdir()
    for f in ("a.py", "handlers/one.py", "handlers/two.py"):
        (tmp_path / f).write_text("x\n")
    s = seam(1, ("handlers/**/*", "a.py"))
    assert verdict.copy_types(s, check.Repo(tmp_path)) == ({"Python": 3}, True)
    (tmp_path / "handlers/notes.md").write_text("x\n")
    assert verdict.copy_types(s, check.Repo(tmp_path))[1] is False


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


def rate(root, reason, *flags):
    """One run: write packets, then answer each the way a rater does, in the file the packet names."""
    assert cli.main(["verdict", "--root", str(root), *flags]) == 0
    for p in (root / ".seams-scan/verdict/packets").glob("*.md"):
        text = p.read_text()
        ids = [line.split("`")[1] for line in text.splitlines() if line.startswith("### ")]
        target = text.split("Output file: `")[1].split("`")[0]
        if os.path.exists(target):
            continue  # an earlier run's packet, which its rater already answered
        with open(target, "x") as fh:  # "x": a packet must never name a file that exists
            json.dump([{"id": i, "verdict": "guard", "reason": reason} for i in ids], fh)


def reasons(root):
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    return {r["id"]: r["reason"] for r in doc["verdicts"]}


def test_a_second_run_keeps_every_earlier_verdict(tmp_path, capsys):
    root = repo(tmp_path, [seam(i) for i in range(20)])
    rate(root, "first")
    rate(root, "second", "--ids", "s3")  # before any collect
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    assert reasons(root) == {f"s{i}": "second" if i == 3 else "first" for i in range(20)}
    assert "19 are from an earlier run" in capsys.readouterr().out
    rate(root, "third", "--ids", "s3,s4")  # and after one
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    got = reasons(root)
    assert len(got) == 20 and got["s3"] == got["s4"] == "third" and got["s5"] == "first"


def test_the_newest_run_wins_past_99_packets(tmp_path):
    root = repo(tmp_path, [seam(1)])
    cli.main(["verdict", "--root", str(root)])
    res = root / ".seams-scan/verdict/results"
    for n, reason in ((99, "old"), (100, "new")):
        (res / f"vd-{n}.json").write_text(json.dumps([{"id": "s1", "verdict": "guard", "reason": reason}]))
    cli.main(["verdict", "--root", str(root), "--collect"])
    assert reasons(root) == {"s1": "new"}


def test_bad_flags_stop_before_any_file_changes(tmp_path, capsys):
    root = repo(tmp_path, [seam(1), seam(2)])
    rate(root, "first")
    folder = root / ".seams-scan/verdict"
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    for flags in (["--batch", "0"], ["--batch", "-5"], ["--ids", ""], ["--ids", " , "], ["--ids", "nope"]):
        assert cli.main(["verdict", "--root", str(root), *flags]) == 2, flags
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == before


def test_collect_skips_a_row_whose_id_is_not_text(tmp_path):
    root = repo(tmp_path, [seam(1), seam(2)])
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps(
        [{"id": ["s1"], "verdict": "guard", "reason": "r"}, {"id": {}, "verdict": "guard", "reason": "r"}, "s1",
         {"id": "s2", "verdict": "guard", "reason": "r"}]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    assert reasons(root) == {"s2": "r"}


def test_collect_without_packets_says_what_to_do(tmp_path, capsys):
    root = repo(tmp_path, [seam(1)])
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 2
    assert "--out" in capsys.readouterr().err


def test_the_hint_repeats_the_folders_and_gives_the_cost(tmp_path, capsys):
    root = repo(tmp_path, [seam(i) for i in range(20)])
    out = tmp_path / "my out"
    assert cli.main(["verdict", "--root", str(root), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert f"seams verdict --collect --root {root} --out '{out}'`" in text
    assert "about $0.50 for 20 seam(s)" in text
    assert f"measured on {verdict.COST_RUN}" in text  # the repos and runs, as CLAUDE.md asks of a cost claim


def test_git_ignores_the_packets_without_a_scan(tmp_path):
    root = repo(tmp_path, [seam(1)])
    cli.main(["verdict", "--root", str(root)])
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    seen = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "-uall"], check=True, capture_output=True, text=True)
    assert "seams.json" in seen.stdout and ".seams-scan" not in seen.stdout


def test_an_unknown_file_type_makes_no_claim_about_imports(tmp_path):
    root = repo(tmp_path, [seam(1, ("a.nix", "b.nix"))])
    cli.main(["verdict", "--root", str(root)])
    text = (root / ".seams-scan/verdict/packets/vd-01.md").read_text()
    assert "Not every type is known" in text and "no single import" not in text
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps([collapse("s1")]))
    cli.main(["verdict", "--root", str(root), "--collect"])
    assert "Check this one" not in (root / ".seams-scan/verdict/verdict-report.md").read_text()


def test_collect_checks_the_target_in_the_repo(tmp_path):
    root = repo(tmp_path, [seam(i) for i in range(1, 6)])
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps([
        collapse("s1", target="nope.py"), collapse("s2", target_exists=False), collapse("s3"),
        collapse("s4", touches=["../outside.py"]), collapse("s5", target="/etc/passwd")]))
    cli.main(["verdict", "--root", str(root), "--collect"])
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    assert {r["id"]: r["target_exists"] for r in doc["verdicts"]} == {"s1": False, "s2": True, "s3": True}
    report = (root / ".seams-scan/verdict/verdict-report.md").read_text()
    assert "`s1`: the rater said the target `nope.py` exists, but it does not." in report
    assert "`s2`: the rater said the target `a.py` is a new file, but it exists." in report
    assert "`s3`: the rater" not in report
    assert "'../outside.py' leaves the repo" in report and "'/etc/passwd' is absolute" in report


def test_results_the_repo_shipped_are_never_taken_for_paid_ones(tmp_path, capsys):
    root = repo(tmp_path, [seam(1)])
    res = root / ".seams-scan/verdict/results"
    res.mkdir(parents=True)
    (res / "vd-01.json").write_text(json.dumps([{"id": "s1", "verdict": "guard", "reason": "forged"}]))
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0  # git does not track it: a run on this machine
    subprocess.run(["git", "-C", str(root), "add", "-f", ".seams-scan/verdict/results/vd-01.json"], check=True)
    (root / ".seams-scan/verdict/verdicts.json").unlink()
    for flags in ([], ["--collect"]):
        assert cli.main(["verdict", "--root", str(root), *flags]) == 2
        assert "git tracks 1 file(s)" in capsys.readouterr().err
    assert not (root / ".seams-scan/verdict/verdicts.json").exists()


def test_a_shipped_folder_that_poses_as_a_git_repo_runs_nothing(tmp_path, capsys):
    (tmp_path / "r").mkdir()
    root, proof = repo(tmp_path / "r", [seam(1)]), tmp_path / "RAN"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    base = root / ".seams-scan/verdict"
    for d in ("objects", "refs", "results"):
        (base / d).mkdir(parents=True)
    (base / "HEAD").write_text("ref: refs/heads/main\n")
    (base / "config").write_text(f'[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tworktree = {base}\n'
                                 f'\tfsmonitor = "touch {proof}; false"\n')
    for flags in ([], ["--collect"]):
        cli.main(["verdict", "--root", str(root), *flags])
        assert not proof.exists()
    subprocess.run(["git", "-C", str(root), "add", "-f", ".seams-scan/verdict/config"], check=True)
    assert cli.main(["verdict", "--root", str(root)]) == 2  # and the folder still counts as shipped
    assert "git tracks 1 file(s)" in capsys.readouterr().err


def test_shipped_results_count_in_a_submodule_and_in_another_case(tmp_path, capsys):
    def git(*a, cwd):
        subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
    for name in ("sub", "case"):
        (tmp_path / name).mkdir()
        root = repo(tmp_path / name, [seam(1)])
        scan = root / ".seams-scan"
        (scan / "verdict/results").mkdir(parents=True)
        (scan / "verdict/results/vd-01.json").write_text("[]")
        git("init", "-q", cwd=root)
        if name == "sub":  # the outer repo tracks .seams-scan as one entry
            git("init", "-q", cwd=scan)
            git("add", "-f", ".", cwd=scan)
            git("commit", "-qm", "x", cwd=scan)
            git("add", "-f", ".seams-scan", cwd=root)
        else:  # the index says .Seams-Scan, and a disk that ignores case puts the file in .seams-scan
            blob = subprocess.run(["git", "-C", str(root), "hash-object", "-w", "--stdin"], input="[]", text=True,
                                  capture_output=True, check=True).stdout.strip()
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},.Seams-Scan/verdict/results/vd-01.json", cwd=root)
        for flags in ([], ["--collect"]):
            assert cli.main(["verdict", "--root", str(root), *flags]) == 2, name
            assert "git tracks 1 file(s)" in capsys.readouterr().err


@pytest.mark.parametrize("on_disk, in_index", [
    (b"caf\xe9", b"caf\xe9"),  # not UTF-8
    ("caf\u00e9".encode(), "cafe\u0301".encode()),  # one accented letter, written two ways: one folder on a Mac
])
def test_shipped_results_count_under_any_folder_name(tmp_path, on_disk, in_index):
    try:
        root = tmp_path / os.fsdecode(on_disk)
        root.mkdir()
    except OSError:
        pytest.skip("this disk cannot hold the name")
    repo(root, [seam(1)])
    (root / ".seams-scan/verdict/results").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    blob = subprocess.run(["git", "-C", str(tmp_path), "hash-object", "-w", "--stdin"], input=b"[]", capture_output=True,
                          check=True).stdout.strip()
    subprocess.run(["git", "-C", str(tmp_path), "-c", "core.precomposeunicode=false", "update-index", "--add", "--cacheinfo",
                    b"100644," + blob + b"," + in_index + b"/.seams-scan/verdict/results/vd-01.json"], check=True)
    with pytest.raises(ValueError, match="git tracks 1 file"):
        verdict.write_packets(root / "seams.json", root, root / ".seams-scan")


def test_when_git_cannot_answer_the_run_stops(tmp_path, capsys):
    root = repo(tmp_path, [seam(1)])
    (root / ".seams-scan/verdict/results").mkdir(parents=True)
    (root / ".git").write_text("gitdir: /nowhere\n")
    assert cli.main(["verdict", "--root", str(root)]) == 2
    assert "git could not say" in capsys.readouterr().err
    (root / ".git").unlink()
    assert cli.main(["verdict", "--root", str(root)]) == 0  # no git at all: nothing to ask


def test_a_root_inside_a_bigger_repo_is_checked_too(tmp_path, capsys):
    (tmp_path / "pkg").mkdir()
    root = repo(tmp_path / "pkg", [seam(1)])
    res = root / ".seams-scan/verdict/results"
    res.mkdir(parents=True)
    (res / "vd-01.json").write_text("[]")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-f", "."], check=True)
    assert cli.main(["verdict", "--root", str(root)]) == 2
    assert "git tracks 1 file(s)" in capsys.readouterr().err


def test_text_utf8_cannot_hold_leaves_no_empty_file(tmp_path):
    root = repo(tmp_path, [seam(1, title="Half an emoji \ud83d")])
    assert cli.main(["verdict", "--root", str(root)]) == 0
    assert "Half an emoji" in (root / ".seams-scan/verdict/packets/vd-01.md").read_text()
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps([collapse("s1", reason="Half \ud83d")]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    assert "Half" in (root / ".seams-scan/verdict/verdict-report.md").read_text()


def test_brief_example_matches_what_collect_accepts():
    brief = verdict.BRIEF.read_text()
    example = json.loads(brief.split("```json", 1)[1].split("```", 1)[0])
    assert [verdict.problem(r) for r in example] == [None] * len(example)
    by_verdict = {r["verdict"]: r for r in example}
    assert set(by_verdict) == set(verdict.VERDICTS)
    assert set(by_verdict["collapse"]) == set(verdict.FIELDS)
    assert set(by_verdict["guard"]) == set(verdict.GUARD_FIELDS)


# From the review of #5.

def test_when_git_cannot_answer_no_rater_starts(tmp_path, capsys):
    root = repo(tmp_path, [seam(1)])
    (root / ".git").write_text("gitdir: /nowhere\n")
    assert cli.main(["verdict", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "git could not say" in err and "No rater has started" in err
    assert not (root / ".seams-scan/verdict/packets").exists()


def test_a_folder_or_a_spaced_path_is_not_a_target(tmp_path):
    root = repo(tmp_path, [seam(i) for i in range(1, 6)])
    (root / "src").mkdir()
    (root / "src/x.py").write_text("x\n")
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps([
        collapse("s1", target="src/"), collapse("s2", target="src"), collapse("s3", touches=["x.py/"]),
        collapse("s4", target=" a.py"), collapse("s5")]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    assert [r["id"] for r in doc["verdicts"]] == ["s5"]
    report = (root / ".seams-scan/verdict/verdict-report.md").read_text()
    assert "is a folder, not a file" in report and "starts or ends with a space" in report
    assert "'x.py/' is not in plain form" in report


def test_collect_before_any_rater_wrote_is_not_a_success(tmp_path, capsys):
    root = repo(tmp_path, [seam(1)])
    assert cli.main(["verdict", "--root", str(root)]) == 0
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 2
    assert "holds no results" in capsys.readouterr().err
    assert not (root / ".seams-scan/verdict/verdicts.json").exists()


def test_a_new_run_leaves_the_packets_a_rater_may_still_read(tmp_path, capsys):
    root = repo(tmp_path, [seam(i) for i in range(1, 4)])
    assert cli.main(["verdict", "--root", str(root)]) == 0
    assert "vd-01.md" in capsys.readouterr().out
    assert cli.main(["verdict", "--root", str(root), "--ids", "s2"]) == 0
    assert "new verdict packet(s)" in capsys.readouterr().out
    assert sorted(p.name for p in (root / ".seams-scan/verdict/packets").glob("*.md")) == ["vd-01.md", "vd-02.md"]


def test_the_docs_state_the_verdict_cost_the_code_uses():
    from pathlib import Path
    lines = (Path(__file__).parent.parent / "docs/passes.md").read_text(encoding="utf-8").splitlines()
    row = next(line for line in lines if line.startswith("| Verdict, per seam |"))
    assert f"about ${verdict.COST}" in row and verdict.COST_RUN in row and f"{verdict.BATCH} seams per agent" in row
    assert f"{verdict.BATCH} seams per agent" in next(line for line in lines if line.startswith("| Verdict |"))
    assert cli.build_parser().parse_args(["verdict"]).batch == verdict.BATCH


# From the second review of #5.

def test_a_path_no_file_name_can_hold_skips_one_row_not_the_collect(tmp_path):
    root = repo(tmp_path, [seam(1), seam(2)])
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps([
        collapse("s1", target="x\ud83d.py"), {"id": "s2", "verdict": "guard", "reason": "Apart."}]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    assert [r["id"] for r in doc["verdicts"]] == ["s2"]
    assert "holds a character no file name here can hold" in (root / ".seams-scan/verdict/verdict-report.md").read_text()


def test_an_html_copy_makes_no_claim_about_imports(tmp_path):
    assert verdict.copy_types(seam(1, ("app/views.py", "app/templates/order.html")), check.Repo(tmp_path))[1] is None
    assert verdict.copy_types(seam(1, ("x.component.ts", "x.component.html")), check.Repo(tmp_path))[1] is None


def test_no_git_command_is_named_as_that(tmp_path, monkeypatch, capsys):
    root = repo(tmp_path, [seam(1)])
    (root / ".git").mkdir()

    def no_git(*a, **k):
        raise FileNotFoundError(2, "No such file or directory", "git")
    monkeypatch.setattr(verdict.subprocess, "run", no_git)
    assert cli.main(["verdict", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "no git command" in err and "safe.directory" not in err


def test_a_later_good_row_clears_an_earlier_problem(tmp_path):
    root = repo(tmp_path, [seam(i) for i in range(1, 4)])
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps(
        [collapse("s1", target="a.py/"), collapse("s2", target="b.py/"), {"id": "s3", "verdict": "guard", "reason": "A."}]))
    cli.main(["verdict", "--root", str(root), "--ids", "s1"])
    (root / ".seams-scan/verdict/results/vd-02.json").write_text(json.dumps(
        [{"id": "s1", "verdict": "guard", "reason": "Fixed."}]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    report = (root / ".seams-scan/verdict/verdict-report.md").read_text()
    assert "'a.py/'" not in report and "'b.py/'" in report  # s1 has a good row now, s2 still has none


def test_no_seam_to_rate_writes_nothing_and_keeps_the_last_run(tmp_path, capsys):
    root = repo(tmp_path, [seam(1)])
    assert cli.main(["verdict", "--root", str(root)]) == 0
    last = (root / ".seams-scan/verdict/last-run.txt").read_text()
    (root / "empty.json").write_text(json.dumps({"schema_version": 1, "seams": []}))
    capsys.readouterr()
    assert cli.main(["verdict", "--root", str(root), "--registry", str(root / "empty.json")]) == 0
    out = capsys.readouterr().out
    assert "no seam to rate" in out and "Start one" not in out
    assert (root / ".seams-scan/verdict/last-run.txt").read_text() == last


def test_the_target_counts_among_the_files_a_collapse_touches(tmp_path):
    root = repo(tmp_path, [seam(1)])
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps(
        [collapse("s1", target="new.py", target_exists=False, touches=["a.py", "b.py"])]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    assert doc["verdicts"][0]["touches"] == ["new.py", "a.py", "b.py"]


# From the third review of #5.

def test_deeply_nested_results_are_a_file_that_could_not_be_read(tmp_path):
    root = repo(tmp_path, [seam(1), seam(2)])
    cli.main(["verdict", "--root", str(root)])
    res = root / ".seams-scan/verdict/results"
    (res / "vd-01.json").write_text(json.dumps([{"id": "s2", "verdict": "guard", "reason": "Apart."}]))
    (res / "vd-02.json").write_text("[" * 100000 + "]" * 100000)
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    assert [r["id"] for r in doc["verdicts"]] == ["s2"]
    assert "`vd-02.json`: could not be read" in (root / ".seams-scan/verdict/verdict-report.md").read_text()


def test_a_data_file_that_code_can_import_makes_no_claim(tmp_path):
    for data in ("shared/limits.json", "config/limits.yaml", "limits.toml"):
        assert verdict.copy_types(seam(1, ("src/constants.ts", data)), check.Repo(tmp_path))[1] is None
    assert verdict.copy_types(seam(1, ("src/constants.ts", "README.md")), check.Repo(tmp_path))[1] is False


def test_a_folder_among_the_touched_files_skips_the_row(tmp_path):
    root = repo(tmp_path, [seam(1), seam(2)])
    (root / "app/orders").mkdir(parents=True)
    cli.main(["verdict", "--root", str(root)])
    (root / ".seams-scan/verdict/results/vd-01.json").write_text(json.dumps(
        [collapse("s1", touches=["app/orders", "a.py"]), collapse("s2")]))
    assert cli.main(["verdict", "--root", str(root), "--collect"]) == 0
    doc = json.loads((root / ".seams-scan/verdict/verdicts.json").read_text())
    assert [r["id"] for r in doc["verdicts"]] == ["s2"]
    assert "'app/orders' is a folder, not a file" in (root / ".seams-scan/verdict/verdict-report.md").read_text()
