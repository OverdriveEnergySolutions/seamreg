"""The `seams` command.

Built: init, check (with --changed, --staged and --diff), schema, scan,
split, merge, notes, verify, tie, next, triage and mcp. Each stage reads and writes
plain files, so one stage can run without the others.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from seams import OUT_DIR
from seams import check as checker
from seams import results
from seams.check import RULES_IGNORE_LINES
from seams import split as splitter

DEFAULT_CHECKER = "scripts/seams_check.py"
EMPTY_REGISTRY = {"schema_version": 1, "seams": []}

SNIPPETS = Path(__file__).with_name("snippets")


def snippet(name, checker=DEFAULT_CHECKER):
    """A setup snippet shipped with the package, pointed at this repo's checker copy."""
    return (SNIPPETS / name).read_text(encoding="utf-8").replace(DEFAULT_CHECKER, checker)


def _indent(text):
    return "\n".join("    " + line if line else "" for line in text.rstrip("\n").split("\n"))


def setup_text(root, checker):
    claude_ignored = _claude_ignored(root)
    hook_file = ".claude/settings.local.json" if claude_ignored else ".claude/settings.json"
    lines = ["Add these now:", "",
             "1. CI. A workflow file. On a pull request it posts one comment, and edits it on",
             "   each push. If the repo takes pull requests from forks, use the two files",
             "   github-actions-forks.yml and github-actions-forks-comment.yml in",
             f"   {SNIPPETS}",
             "   instead: a fork's token cannot post.", "", _indent(snippet("github-actions.yml", checker)), "",
             f"2. Claude Code: warn the agent before it edits one copy of a seam. Add to {hook_file}:", "",
             _indent(snippet("claude-code-settings.json", checker))]
    if claude_ignored:
        lines += ["", "   .claude/ is ignored by git here, so this hook reaches this machine only. To give it",
                  "   to the team, un-ignore .claude/settings.json, or have the script that sets up a",
                  "   clone write it to the project's .claude/settings.json. Never put it in the",
                  "   user-wide ~/.claude/settings.json: it would run in every repo on the machine."]
    lines += ["", "3. A commit check, for edits made without an agent. " + _hook_setup(root), "",
              "   With the pre-commit framework:", "",
              _indent(snippet("pre-commit.yaml", checker)), "",
              "   With a plain git hook, add these lines to it instead:", "",
              _indent(snippet("git-hook.sh", checker)), "",
              "4. Planning. Paste this into CLAUDE.md or AGENTS.md. It helps before the registry",
              "   holds anything: it tells the agent to look for every copy of what it changes.", "",
              _indent(snippet("agent-instructions.md", checker)), "",
              "After the first review (`seams merge --apply`):", "",
              '5. Notes. Add "notes" to seams.json, then run `seams notes` and commit what it writes.',
              '   One value, or a list for each kind of agent that works in the repo:',
              '   "rules" writes .claude/rules/seams/ for Claude Code, "cursor" writes',
              '   .cursor/rules/seams/, and "copilot" writes .github/instructions/seams-*.',
              '   Each note costs nothing until a copy is opened. "rules" needs .claude/rules/',
              '   in git. If .gitignore ignores .claude/, replace that line with these:',
              *[f"       {line}" for line in RULES_IGNORE_LINES],
              '   "claude-md" and "agents-md" write blocks into CLAUDE.md or AGENTS.md files',
              '   (high and medium risk). "claude-md-high" and "agents-md-high" keep only',
              '   high risk, for a large registry.', "",
              "6. Any agent: the same lookups as an MCP server. For Claude Code, commit this as .mcp.json;",
              "   other agents take the same command in their own MCP config:", "",
              _indent(snippet("mcp.json", checker)), ""]
    return "\n".join(lines)


def _hook_setup(root):
    """Which commit-hook setup the repo has, in one sentence for the printout."""
    root = Path(root)
    if (root / ".pre-commit-config.yaml").is_file():
        return "This repo uses the pre-commit framework: add the first form to .pre-commit-config.yaml."
    if (root / ".husky").is_dir():
        return "This repo uses husky: add the plain lines to .husky/pre-commit."
    hooks_path = checker._git(root, "config", "core.hooksPath") if (root / ".git").exists() else None
    if hooks_path and hooks_path.returncode == 0 and hooks_path.stdout.strip():
        return f"This repo keeps its hooks in {hooks_path.stdout.strip()}: add the plain lines to pre-commit there."
    return ("This repo has no commit-hook setup that git tracks. Skip this item, or put the plain lines in "
            ".git/hooks/pre-commit, which reaches only this clone. Adding a hook manager only for this check "
            "is the owner's call. The CI job and the Claude Code hook still cover pull requests and agent edits.")


def _claude_ignored(root):
    return checker._ignored(root, ".claude/settings.json")


def _version_key(version):
    return tuple(int(n) for n in re.findall(r"\d+", version or "")[:3])


def _checker_copy(root):
    """The repo-relative path of the repo's copy of the checker, or None. `seams init --checker` can put it anywhere."""
    return checker.find_copy(root)


def _checker_version(path):
    """The version a copy of the checker states, or None for a file that is not one or cannot be read."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'^__version__ = "([^"]+)"', text, re.M)
    return m.group(1) if m else None


def cmd_init(args):
    root = Path(args.root)
    problem = checker.path_problem(args.checker)
    if problem:
        print(f"seams: --checker '{args.checker}' {problem}", file=sys.stderr)
        return 2
    dest = root / args.checker
    body = Path(checker.__file__).read_bytes()
    if dest.exists() and not dest.is_file():
        print(f"seams: --checker '{args.checker}' is a folder, not a file. Nothing changed.", file=sys.stderr)
        return 2

    found = _checker_version(dest) if dest.exists() else None
    if _version_key(found) > _version_key(checker.__version__):
        print(f"seams: {args.checker} is checker {found}, and this tool is older ({checker.__version__}). "
              "Nothing changed. Update the seams tool instead.", file=sys.stderr)
        return 1
    if dest.exists() and dest.read_bytes() != body and not args.upgrade:
        print(f"seams: {args.checker} exists and is not checker {checker.__version__} "
              f"(it is {_checker_version(dest) or 'unknown'}). "
              "Run `seams init --upgrade` to replace it.", file=sys.stderr)
        return 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    dest.chmod(0o755)
    print(f"wrote {args.checker} (checker {checker.__version__})")

    reg = root / checker.REGISTRY
    if reg.exists():
        print(f"kept {checker.REGISTRY}")
    else:
        reg.write_text(json.dumps(EMPTY_REGISTRY, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {checker.REGISTRY} (empty)")
    print()
    print(setup_text(root, args.checker))
    return 0


def _warn_other_version(root, rel, notes=False):
    """Say so when the repo's copy of the checker is not this version: CI runs the copy."""
    copy = Path(root) / rel
    if copy.is_file():
        found = _checker_version(copy)
        if found != checker.__version__:
            where = "" if rel == DEFAULT_CHECKER else f" --checker {shlex.quote(rel)}"
            if str(root) not in ("", "."):  # the path is relative to --root
                where = f" --root {shlex.quote(str(root))}{where}"
            fix = ("Update the seams tool: it is older than the copy."
                   if _version_key(found) > _version_key(checker.__version__) else
                   f"Run `seams init --upgrade{where}` to match them.")
            print(f"seams: warning: {rel} is checker {found or 'unknown'}, "
                  f"this tool is {checker.__version__}. CI runs the copy"
                  f"{', and it may call the notes this writes out of date' if notes else ''}. {fix}", file=sys.stderr)


def cmd_check(args):
    _warn_other_version(args.root, args.checker)
    passthrough = ["--root", args.root]
    if args.registry:
        passthrough += ["--registry", args.registry]
    if args.changed:
        passthrough += ["--changed", *args.changed]
    if args.diff:
        passthrough += ["--diff", args.diff]
    if args.staged:
        passthrough.append("--staged")
    if args.about:
        passthrough += ["--about", args.about]
    if args.fail_untied:
        passthrough.append("--fail-untied")
    if args.markdown:
        passthrough.append("--markdown")
    return checker.main(passthrough)


def cmd_notes(args):
    copy = _checker_copy(args.root)
    if copy:
        _warn_other_version(args.root, copy, notes=True)
    return checker.main(["--root", args.root, "--notes"])


def cmd_schema(args):
    schema = (checker.SETTINGS_SCHEMA if args.settings else
              checker.PRIMITIVES_SCHEMA if args.primitives else checker.SCHEMA)
    text = json.dumps(schema, indent=2) + "\n"
    if args.write:
        Path(args.write).write_text(text, encoding="utf-8")
        print(f"wrote {args.write}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_scan(args):
    from seams import scan

    root = Path(args.root)
    if not root.is_dir():
        print(f"seams: root '{root}' is not a folder", file=sys.stderr)
        return 2
    out = _out(args)
    registry = None
    reg_path = root / checker.REGISTRY
    if reg_path.exists():
        try:
            registry = checker.load(reg_path)
            if checker.validate_errors(registry):
                raise ValueError("it does not match the schema")
        except ValueError as e:
            print(f"seams: warning: ignoring {checker.REGISTRY} ({e}); leads are not marked covered.",
                  file=sys.stderr)
            registry = None
    baseline = None
    base_path = root / scan.BASELINE
    if base_path.exists():
        try:
            baseline = scan.load_baseline(base_path)
        except ValueError as e:
            print(f"seams: warning: ignoring it: {e}", file=sys.stderr)
    if args.new and registry is None and baseline is None:
        print(f"seams: --new needs a {checker.REGISTRY} or a {scan.BASELINE} to compare against.",
              file=sys.stderr)
        return 2
    try:
        doc = scan.scan(root, registry=registry, since=args.since, baseline=baseline)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"seams: cannot list the changes since {args.since}: {e}", file=sys.stderr)
        return 2
    scan.write(doc, out, only_new=args.new)
    print(f"read {doc['files_read']} files ({doc['lines_read']} lines) in "
          f"{len(doc['areas'])} areas, {doc['seconds']} s")
    if doc.get("since"):
        print(f"kept leads that touch the {doc['since']['changed_files']} files changed since {args.since}")
    for kind, c in doc["counts"].items():
        new = f", {c['new']:5} new" if registry or baseline is not None else ""
        print(f"  {kind:14} {c['all']:6} leads, {c['cross_area']:5} across areas{new}")
    if doc.get("registry"):
        r = doc["registry"]
        print(f"the scan has a lead for {len(r['found_by_scan'])} of the {r['seams']} seams in {checker.REGISTRY}")
    print(f"wrote {out / 'leads.md'} and leads.json. Leads are hints, not seams.")
    return 0


def cmd_baseline(args):
    from seams import scan

    out = _out(args)
    try:
        doc = splitter.load_leads(out)
    except FileNotFoundError:
        print(f"seams: no {out / 'leads.json'}. Run `seams scan` first.", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    if doc.get("since"):
        print("seams: this scan was filtered with --since, so it does not hold every lead. "
              "Run `seams scan` without --since, then `seams baseline`.", file=sys.stderr)
        return 2
    path = Path(args.root) / scan.BASELINE
    old = scan.load_baseline(path) if path.exists() else set()
    shown = out / "shown.json"
    if shown.exists():
        new = set(json.loads(shown.read_text(encoding="utf-8")))
        what = "leads the review packets showed"
    else:
        new = {l["fingerprint"] for l in doc["leads"]}
        what = "leads in the last scan (no split ran, so all of them)"
    scan.write_baseline(path, old | new)
    covered = sum(1 for l in doc["leads"] if l.get("fingerprint") in new)
    print(f"wrote {scan.BASELINE}: {len(old | new)} lead fingerprints ({len(new - old)} added, from the {what}: "
          f"{len(new)} fingerprints for {covered} leads, because leads of the same kind in the same files "
          "count once). Commit it: a re-scan treats these leads as old.")
    return 0


def cmd_apply(args):
    from seams import merge

    out = _out(args)
    if not (out / "seams.proposed.json").exists():
        print(f"seams: no {out / 'seams.proposed.json'}. Run `seams merge` first.", file=sys.stderr)
        return 2
    confirm = [i for i in (args.confirm or "").split(",") if i]
    proposed, errors = merge.apply_proposal(args.root, out, confirm)
    if errors:
        for e in errors:
            print(e)
        print(f"seams: the proposal fails the check ({len(errors)} problem(s)). {checker.REGISTRY} is unchanged.")
        return 1
    print(f"wrote {checker.REGISTRY} ({len(proposed['seams'])} seams) from {out / 'seams.proposed.json'}."
          + (f" Drift confirmed: {', '.join(confirm)}." if confirm else ""))
    if (out / "leads.json").exists():
        cmd_baseline(args)
    return 0


def cmd_rerate(args):
    from seams import rerate

    out = _out(args)
    reg = Path(args.registry) if args.registry else Path(args.root) / checker.REGISTRY
    if not reg.exists():
        print(f"seams: no {reg}.", file=sys.stderr)
        return 2
    try:
        if args.collect:
            if _no_results(out, "rerate"):
                return 2
            lines, counts, errors = rerate.collect(reg, out)
            report = out / "rerate" / "rerate-report.md"
            report.write_text("# Risk re-rating report\n\n" + ("\n".join(lines) or "No risk changed.") + "\n",
                              encoding="utf-8", errors="replace")
            if errors:
                print(f"seams: the result does not match the schema; {reg} is unchanged.", file=sys.stderr)
                return 1
            if not counts["rated"]:
                print(f"seams: no row in {counts['files']} result file(s) could be used, so {reg} is unchanged. "
                      f"The result files are kept. The reasons are in {report}.", file=sys.stderr)
                return 1
            print(f"{counts['rated']} seams rated from {counts['files']} file(s): {counts['up']} raised, "
                  f"{counts['down']} lowered, written to {reg}. Report: {report}")
            return 0
        ids = [i.strip() for i in args.ids.split(",") if i.strip()] if args.ids else None
        paths = rerate.write_packets(reg, args.root, out, args.batch, ids=ids)
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    print(f"{len(paths)} re-rating packet(s) in {out / 'rerate' / 'packets'}. Start one seam-risk-rater agent per "
          "packet, then run `seams rerate --collect`.")
    return 0


def cmd_verdict(args):
    from seams import verdict

    out = _out(args)
    reg = Path(args.registry) if args.registry else Path(args.root) / checker.REGISTRY
    if not reg.exists():
        print(f"seams: no {reg}.", file=sys.stderr)
        return 2
    try:
        if args.collect:
            if _no_results(out, "verdict"):
                return 2
            lines, counts = verdict.collect(reg, args.root, out)
            report = out / "verdict" / "verdict-report.md"
            results.write(report, "# Verdict report\n\n" + "\n".join(lines) + "\n")
            print(f"{counts['rated']} seams have a verdict from {counts['files']} file(s): {counts['guard']} guard, "
                  f"{counts['collapse']} collapse ({counts['reversible_easy']} easy to undo). {counts['missing']} have "
                  f"none. {counts['earlier']} are from an earlier run. Written to {out / 'verdict' / verdict.OUTPUT}. Report: {report}. The registry is unchanged.")
            return 0
        ids = None if args.ids is None else [i.strip() for i in args.ids.split(",") if i.strip()]
        paths, n = verdict.write_packets(reg, args.root, out, args.batch, ids=ids)
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    again = "".join(f" --{k} {shlex.quote(v)}" for k, v in (("root", args.root if args.root != "." else None),
                                                           ("out", args.out), ("registry", args.registry)) if v)
    if not paths:
        print("seams: no seam to rate, so no packet was written and no rater needs to start.")
        return 0
    which = f"{paths[0].name}" if len(paths) == 1 else f"{paths[0].name} to {paths[-1].name}"
    print(f"{len(paths)} new verdict packet(s) in {out / 'verdict' / 'packets'}: {which}. Start one seam-verdict-rater "
          f"agent for each new packet, then run `seams verdict --collect{again}`.")
    print(f"Cost: about ${n * verdict.COST:.2f} for {n} seam(s) with Opus at medium effort (measured on "
          f"{verdict.COST_RUN}).")
    return 0


def _no_results(out, step):
    """True, after a message, when --collect has no results to read: a typo in --out, a step that was not
    run, or agents that have not written yet. Without this, collect would report 0 results as a success
    and write the registry."""
    folder = Path(out) / step / "results"
    if folder.is_dir() and any(folder.glob("*.json")):
        return False
    print(f"seams: {folder} holds no results, so there is nothing to collect, and seams changed nothing. "
          f"Check --out, or run `seams {step}` and its agents first.", file=sys.stderr)
    return True


def cmd_verify(args):
    from seams import verify

    out = _out(args)
    reg = Path(args.registry) if args.registry else Path(args.root) / checker.REGISTRY
    if not reg.exists():
        print(f"seams: no {reg}.", file=sys.stderr)
        return 2
    if args.collect:
        if _no_results(out, "verify"):
            return 2
        try:
            lines, private, errors, counts = verify.collect(reg, out)
        except ValueError as e:
            print(f"seams: {e}", file=sys.stderr)
            return 2
        report = out / "verify" / "verify-report.md"
        report.parent.mkdir(parents=True, exist_ok=True)
        results.write(report, "# Drift check report\n\nDrift here comes from reading code. Confirm it before "
                          "anyone calls it a bug: read both sides, and when the copies differ as stated, run "
                          "`seams apply --confirm <id,id>`.\n\n" + "\n".join(lines) + "\n")
        if private:
            from seams import merge
            merge.write_private(out / "verify" / "private-findings.md",
                                "# Private findings from the drift check\n\n", "\n".join(private))
            print(f"security findings kept out of the registry: {out / 'verify' / 'private-findings.md'}")
        if errors:
            print(f"seams: the result does not match the schema; {reg} is unchanged.", file=sys.stderr)
            return 1
        print(f"{counts['files']} result file(s), {counts['drift']} with new drift written to {reg}, "
              f"{counts['sensitive']} security finding(s). Report: {report}")
        return 0
    ids = set(args.ids.split(",")) if args.ids else None
    try:
        chosen = verify.write_packets(reg, args.root, out, tuple(args.risk.split(",")), ids, args.all,
                                      args.sample, args.seed, args.reading)
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    print(f"{len(chosen)} drift-check packet(s) in {out / 'verify' / 'packets'}, replacing any from "
          "an earlier run. Start one seam-drift-checker agent per packet, then run `seams verify --collect`.")
    if chosen:
        print(verify.cost_text(len(chosen)))
    if args.sample is not None:
        print("picked at random: " + ", ".join(s["id"] for s in chosen))
    return 0




def _out(args):
    """The output folder as the commands name it in what they print. The checks in main() use
    _default_out, the real path of the same folder, and compare folders by the disk's own ids."""
    return Path(args.out) if args.out else Path(args.root) / OUT_DIR


# The files in the repo, outside the output folder, that each command can write (merge with --apply, and
# verify, rerate and tie with --collect). A command that is not here is held to both, and a test fails
# until it is listed.
WRITES = {
    "init": (checker.REGISTRY,), "baseline": ("seams.baseline.json",),
    "merge": (checker.REGISTRY, "seams.baseline.json"), "apply": (checker.REGISTRY, "seams.baseline.json"),
    "verify": (checker.REGISTRY,), "rerate": (checker.REGISTRY,), "tie": (checker.REGISTRY,),
    "scan": (), "split": (), "verdict": (), "report-miss": (), "looked-at": (), "presets": (), "run": (), "spend": (), "next": (),
    "triage": (),
}


def _within(path, folder):
    return path == folder or folder in path.parents


def _steps(path):
    """(where an absolute path starts, its parts). On POSIX "//x" is "/x", though pathlib keeps the two apart."""
    path = Path(path)
    return Path("/" if os.name == "posix" else path.anchor), list(path.parts[1:])


def _repo_link(path, root=None):
    """(link, repo) for the first link that opening `path` goes through and a repo could have shipped, or None.

    That is a link inside any git work tree, or inside `root` when there is no git. Any other link is the
    user's own and is followed. Whether git has the link in its index does not count: a download can ship
    its own .git folder, and its index then says whatever its author wants. Goes one step at a time, the way the system does."""
    (here, parts), hops = _steps(os.path.join(os.getcwd(), path)), 0
    todo = parts[::-1]
    while todo:
        part = todo.pop()
        if part == "..":
            here = here.parent
            continue
        step = here / part
        if not os.path.islink(step):
            here = step
            continue
        repo = next((d for d in (here, *here.parents) if os.path.lexists(d / ".git")), None)
        if repo is None and root and _within(here, root):
            repo = root
        hops += 1
        if repo or hops > 40:  # 40: a loop
            return step, repo
        target = os.readlink(step)
        if os.path.isabs(target):
            here, parts = _steps(target)
        else:
            parts = list(Path(target).parts)
        todo += parts[::-1]
    return None


def _escape(path, root=None, same_name=False):
    """Why writing to `path` could land outside the repo through a link the repo holds, or None. With
    `same_name`, a place outside `root` but in the same repo counts only for a file of the same name: a
    package can share the registry at the top of its repo, and no other file there is safe to overwrite."""
    found = _repo_link(path, root)
    if not found:
        return None
    link, repo = found
    real = Path(os.path.realpath(path))
    if os.path.islink(real):
        return f"{path} goes through {link}, a link that leads nowhere"
    if root and _within(real, root):
        home = root
    elif repo and _within(real, repo) and (not same_name or real.name == Path(path).name):
        home = repo
    else:
        return f"{path} leads outside the repo through the link {link}"
    if ".git" in (part.lower() for part in real.relative_to(home).parts):
        return f"{path} leads into git's own folder through the link {link}"
    return None


def link_problem(args):
    """Why this command could write or delete files outside the repo through a link, or None.

    A repo can commit its own .seams-scan, with links in it that point anywhere. Every command that
    takes --out writes there, and several first delete what an earlier run left. seamreg never makes a
    link in that folder, so any link in it, or inside a repo on the way to it, stops the command. The
    files seamreg writes in the repo itself may be links, but only to a place inside the repo. Without
    git, the repo is the --root folder. A link outside every repo is the user's own."""
    if args.func is cmd_schema:
        return _escape(args.write) if args.write else None
    has_out = hasattr(args, "out")
    if not has_out and args.func not in (cmd_init, cmd_notes):
        return None
    problem = _escape(args.root)
    if problem:
        return problem
    root = Path(os.path.realpath(args.root))
    files = [root / args.checker] if args.func is cmd_init else []
    if args.func is not cmd_notes and getattr(args, "apply", True) and getattr(args, "collect", True):
        for name in WRITES.get(args.command, (checker.REGISTRY, "seams.baseline.json")):
            path = root / name
            if name == checker.REGISTRY and getattr(args, "registry", None):
                path = Path(args.registry)
            if args.func is not cmd_init or not path.exists():  # init keeps a registry that exists
                files.append(path)
    for path in files:
        problem = _escape(path, root, same_name=True)
        if problem:
            return problem
    if not has_out:
        return None
    out = Path(args.out) if args.out else root / OUT_DIR
    found = _repo_link(out, root)
    if found:
        return f"{found[0]} is a link"
    import stat
    for folder, dirs, names in os.walk(out):  # does not go into linked folders
        for name in sorted(dirs + names):
            path = os.path.join(folder, name)
            if os.path.islink(path):
                return f"{Path(folder) / name} is a link"
            try:
                mode = os.lstat(path).st_mode
            except OSError:
                continue  # gone since the listing
            if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):  # a pipe or a device: opening it can hang
                return f"{Path(folder) / name} is a special file, such as a pipe, not a plain file"
    return None


def _same_folder(a, b):
    """True when a and b are one folder. Compares the disk's own ids, so a disk that ignores case or
    accents cannot make one folder look like two."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# Commands that only read the output folder, so a folder in it that cannot be listed does not stop them.
# spend is not here: it can repair its run record.
ONLY_READ = {"presets", "next"}


def _default_out(args):
    return Path(os.path.realpath(args.root)) / OUT_DIR


def _mark_lines(text):
    """The lines of a .gitignore as git reads them: no BOM, no line-ending or trailing spaces, no blank lines."""
    if text.startswith(b"\xef\xbb\xbf"):
        text = text[3:]
    return [line for line in (raw.rstrip(b" ") for raw in text.splitlines()) if line]


def _marked(out):
    """True when `out` holds seamreg's .gitignore, however an editor saved it. It opens the file without
    following a link or waiting on a pipe, checks what it opened, and reads only a few bytes, so nothing
    swapped in after the look can hang it or fill memory."""
    import stat
    from seams.scan import MARK
    mark = out / ".gitignore"
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        if not stat.S_ISREG(os.lstat(mark).st_mode):  # where there is no O_NOFOLLOW
            return False
        fd = os.open(mark, flags)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 64:
                return False
            text = os.read(fd, 65)
        finally:
            os.close(fd)
    except OSError:
        return False
    return _mark_lines(text) == _mark_lines(MARK.encode())


def _ours(out, args):
    """True when seamreg may write in the folder `out`: it is missing, empty, holds seamreg's mark, or is
    the default .seams-scan, which is seamreg's by its name. A default folder that is a link is not: a repo
    can ship one, and the user may then name its target."""
    try:
        if not os.listdir(out):
            return True
    except (FileNotFoundError, NotADirectoryError):
        return True  # the command makes the folder, or fails on its own
    except OSError:
        return True  # unread_problem names a folder it cannot list
    default = _default_out(args)
    return _marked(out) or (not os.path.islink(default) and _same_folder(out, default))


def _say_mark():
    from seams.scan import MARK
    return " and ".join(f"'{line}'" for line in MARK.splitlines())


def _first_stop(target):
    """Where the system stops on the way to target: target itself when it exists, else the last part of
    the path that exists, or the first part that is not a folder. On POSIX a '..' goes up from where a
    link led, as the system does. Windows drops '..' from the text first, so abspath is right there."""
    path = Path(os.path.abspath(target)) if os.name == "nt" else Path(target)
    here = Path(path.anchor) if path.anchor else Path.cwd()
    for part in path.parts[1:] if path.anchor else path.parts:
        if part == "..":
            if os.path.islink(here) and not os.path.exists(here):
                return here  # the system cannot go up from a link to nothing
            here = Path(os.path.realpath(here)).parent
            continue
        step = here / part
        if not os.path.lexists(step):
            return here  # a file, or a link to nothing, stops here too: the caller names it
        here = step
    return here


def out_problem(args):
    """Why the output folder is not seamreg's to write in, or None.

    seamreg writes its .gitignore (MARK, which ignores everything) in its output folder and clears folders
    there. In any other folder that would hide the folder from git and could delete files that are not
    seamreg's. So a typed --out must be missing, empty, or a folder seamreg made. The default .seams-scan is
    seamreg's by its name. A command that only reads may read a folder another tool made, but not the repo
    or a folder above it. No command can use a file."""
    if not hasattr(args, "out"):
        return None
    root = Path(os.path.realpath(args.root))
    if not args.out and not os.path.isdir(root):
        return None  # the command says the root is not a folder; the user typed no --out to fix
    target = Path(args.out) if args.out else _default_out(args)
    if _repo_link(target, root):
        return None  # link_problem names the link; what lies behind it is not the user's to fix
    first = _first_stop(target)
    if os.path.islink(first) and not os.path.exists(first):
        return f"{first} is a link to a folder that does not exist"
    if os.path.lexists(first) and not os.path.isdir(first):
        return f"{first} is a file, not a folder"
    if not args.out:
        return None
    out = Path(os.path.realpath(args.out))
    if any(_same_folder(out, d) for d in (root, *root.parents)):
        return f"{args.out} is the repo or a folder above it"
    if args.command in ONLY_READ:
        return None  # it writes nothing, so it may read a folder that another tool made
    # Inside the repo, only the part below it counts, so a repo that lives under a .git folder still works.
    parts = out.relative_to(root).parts if _within(out, root) else out.parts
    if ".git" in (part.casefold() for part in parts):
        return f"{args.out} is in git's own folder"
    if not _ours(out, args):
        if os.path.lexists(out / ".gitignore"):
            how = "an older seams wrote a .gitignore of a lone *: replace that file"
        else:
            how = "the oldest seams wrote no .gitignore: add one there"
        return (f"{args.out} holds files that seams did not make. If seams made that folder, {how}, as a UTF-8 "
                f"text file of exactly these lines: {_say_mark()}")
    return None


def unread_problem(args):
    """The first folder in the output folder that cannot be listed, or None. It could hold a link that
    the link check never saw. Runs after the link check, so it never walks through a link."""
    if not hasattr(args, "out") or args.command in ONLY_READ:
        return None
    out = Path(args.out) if args.out else _default_out(args)
    unread = []
    for _ in os.walk(out, onerror=unread.append):
        pass
    for e in unread:
        if not (isinstance(e, (FileNotFoundError, NotADirectoryError)) and e.filename == os.fspath(out)):
            return e.filename
    return None


def _mark(out):
    """After a command ran: put seamreg's mark in an output folder that has none, so the next command
    knows the folder is seamreg's. out_problem let the command run, so the folder was missing, empty,
    marked or the default .seams-scan. A command that failed before it made the folder leaves none.
    The mark goes in the real folder, the one out_problem reads; the link check has already refused a
    link that a repo could ship."""
    from seams.scan import MARK
    real = Path(os.path.realpath(out))
    try:
        # An empty folder needs no mark, and a command that failed before it wrote leaves its folder empty.
        if real.is_dir() and os.listdir(real) and not os.path.lexists(real / ".gitignore"):
            (real / ".gitignore").write_bytes(MARK.encode())
    except OSError:
        pass  # the mark only saves the next command a refusal; the command itself is done


def cmd_mcp(args):
    return checker.main(["--mcp", "--root", args.root])


def cmd_report_miss(args):
    from seams import misses
    try:
        r = misses.make_report(args.root, args.changed, args.missed, args.rule, args.summary, args.shape, args.kind,
                               args.cause, args.fix, args.repo, args.public, args.found_by, args.notes)
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    errs = misses.errors(r)
    if errs:
        print("seams: the report does not match its format: " + "; ".join(errs[:3]), file=sys.stderr)
        return 2
    out = _out(args) / "misses"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{r['reported']}-{r['id']}.json"
    path.write_text(json.dumps(r, indent=2) + "\n", encoding="utf-8")
    print(misses.render_md(r), end="")
    print(f"\nSaved the full report: {path} (git ignores it).")
    if r["registry"] == "recorded-rule-missing":
        print("A seam already lists both copies, but its rule did not say this. Sharpen its must_agree too.")
    else:
        print("Add the seam to seams.json in the same change as the fix, with a tie if you can.")
    print("To help seamreg learn this shape, share the text above (an issue on the seamreg repo). "
          + ("It holds the repo and commits." if r["public"] else
             "It holds only the shape: no paths, no commits, no code. Add --public and the commits for a public repo."))
    return 0


def cmd_catalog(args):
    from seams import misses
    reports = misses.load_library(args.folders or None)
    print(misses.catalog_text(reports), end="")
    return 0


def cmd_looked_at(args):
    from seams import lookedat
    out = _out(args)
    doc = lookedat.collect(args.root, args.sources, args.prefix or (), args.passes or ())
    out.mkdir(parents=True, exist_ok=True)
    (out / "looked-at.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(f"{doc['transcripts']} transcript(s): {len(doc['read'])} files read, {len(doc['searched'])} searched. "
          f"Wrote {out / 'looked-at.json'}. `seams split --focus open` shows it to the reviewer.")
    return 0


def cmd_presets(args):
    from seams import presets, spend
    try:
        rep = presets.report(args.root, _out(args), args.preset, args.set or (),
                             spend.last_finished(_out(args), repair=False), args.focus)  # it only reads
    except FileNotFoundError:
        print("seams: no scan yet. Run `seams scan` first: the estimate counts its leads.", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    print(json.dumps(rep, indent=1) if args.json else presets.text(rep))
    return 0


def cmd_run(args):
    from seams import presets, spend
    out = _out(args)
    try:
        if args.action == "start":
            if not args.preset:
                print("seams: name the preset the user chose: --preset standard or --preset all-in", file=sys.stderr)
                return 2
            kinds = [k for k, on in (("diff", args.diff), ("gap", args.gap), ("focus", args.focus)) if on]
            if len(kinds) > 1:
                print("seams: --diff, --gap and --focus each price a different pass: give one.", file=sys.stderr)
                return 2
            rep = presets.report(args.root, out, args.preset, args.set or (), spend.last_finished(out), args.focus)
            row = rep["presets"][args.preset]
            if args.diff and "diff" not in row:
                print("seams: --diff needs a scan made against a registry: run `seams scan --new` in a repo "
                      "with seams.json.", file=sys.stderr)
                return 2
            if (args.gap or args.focus) and not rep["has_registry"]:
                print("seams: a gap or focused pass needs the seams of a first review in seams.json.", file=sys.stderr)
                return 2
            est = row[kinds[0]] if kinds else row["full"]
            # An agent whose cost cannot be read counts at its step's per-packet estimate (0 when unmeasured).
            per = {s: v["per_packet"] or 0 for s, v in est["steps"].items()}
            run = spend.start(out, row["settings"], est["agents"], per)
            print(json.dumps(run, indent=1) if args.json else
                  f"run {run['id']}: {run['preset']}, estimate {_dollars(run['estimate'])}. Start each agent at "
                  "its step's model and effort: " + ", ".join(f"{presets.STEP_TEXT[s]} {v['model']} at {v['effort']}"
                                                            for s, v in run["settings"].items()) + ".")
        else:
            st = spend.finish(out, "stopped" if args.action == "stop" else "finished")
            print(json.dumps(st, indent=1) if args.json else
                  f"run {st['run']} {'stopped' if args.action == 'stop' else 'finished'}: ${st['recorded']:,.2f} "
                  f"spent against an estimate of {_dollars(st['estimate'])}" + _spend_notes(st) + ".")
    except spend.OpenRun as e:
        st = e.state
        print(f"seams: run {st['run']} is still open (${st['recorded']:,.2f} spent). Report it, then close it "
              "with `seams run stop` before starting another.", file=sys.stderr)
        if args.json:
            print(json.dumps(st, indent=1))
        return 2
    except (FileNotFoundError, ValueError) as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    return 0


def _dollars(x):
    return "not measured" if x is None else f"${x:,.2f}"


def _spend_notes(st):
    """What the spend text adds after the dollars: agents still running, costs not known, and agents
    that ran on another model or effort than the preset."""
    notes = []
    if st["running"]:
        notes.append(f"{st['running']} agent(s) still running")
    if st["unknown"]:
        notes.append(f"{len(st['unknown'])} agent(s) with cost unknown, counted at the estimate or at an earlier known cost")
    for setting in ("model", "effort"):
        n = len({d["agent_id"] for d in st["differences"] if d["setting"] == setting})
        if n:
            notes.append(f"{n} agent(s) ran on another {setting} than the preset")
    return "".join(f". {n[0].upper()}{n[1:]}" for n in notes)


def cmd_spend(args):
    from seams import spend
    out = _out(args)
    st = spend.state(out, spend.last_run(out))
    if args.json:
        print(json.dumps(st, indent=1))
    elif st["run"] is None:
        print("No run is recorded.")
    else:
        print(f"run {st['run']} ({st['preset']}, {st['status']}): ${st['recorded']:,.2f} spent against an estimate of "
              f"{_dollars(st['estimate'])}, {len(st['agents'])} agent(s) finished" + _spend_notes(st) + ".")
    return 0


def cmd_next(args):
    from seams import passes
    print(passes.next_text(args.root, _out(args)), end="")
    return 0


def cmd_triage(args):
    from seams import passes
    out = _out(args)
    reg = Path(args.registry) if args.registry else Path(args.root) / checker.REGISTRY
    try:
        data = checker.load(reg)
    except (OSError, ValueError) as e:
        print(f"seams: cannot read {reg}: {e}", file=sys.stderr)
        return 2
    if checker.validate_errors(data):
        print(f"seams: {reg} does not match the schema. Run `seams check`.", file=sys.stderr)
        return 2
    text = passes.triage_text(data, args.top)
    out.mkdir(parents=True, exist_ok=True)
    results.write(out / "triage.md", text)
    print(text, end="")
    print(f"Saved: {out / 'triage.md'}")
    return 0


def cmd_tie(args):
    from seams import tie

    out = _out(args)
    reg = Path(args.registry) if args.registry else Path(args.root) / checker.REGISTRY
    if not reg.exists():
        print(f"seams: no {reg}.", file=sys.stderr)
        return 2
    try:
        if args.collect:
            if _no_results(out, "tie"):
                return 2
            lines, errors, counts = tie.collect(reg, args.root, out)
            report = out / "tie" / "tie-report.md"
            report.parent.mkdir(parents=True, exist_ok=True)
            results.write(report, "# Tie report\n\n" + "\n".join(lines) + "\n")
            print("\n".join(lines))
            if errors:
                print(f"seams: the result does not match the schema; {reg} is unchanged.", file=sys.stderr)
                return 1
            print(f"{counts['files']} result(s): {counts['added']} tie(s) added to {reg}, "
                  f"{counts['refused']} not added. Report: {report}. Review the new tests like any "
                  "other code, then commit them with seams.json.")
            return 0
        ids = list(args.ids)
        if args.untied:
            ids += tie.untied(tie._load_valid(reg), tuple(args.risk.split(",")))
        if not ids:
            print("seams: name the seam ids to tie, or pass --untied.", file=sys.stderr)
            return 2
        chosen, fws = tie.write_packets(reg, args.root, out, ids)
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    print(f"{len(chosen)} tie packet(s) in {out / 'tie' / 'packets'}, replacing any from an earlier run. "
          "Start one seam-tie-writer agent per packet, then run `seams tie --collect`.")
    print("Test frameworks found: " + (", ".join(f"{f['name']} ({f['evidence']})" for f in fws) or
                                       "none. The agents will look for one, or say there is none."))
    print("Each agent writes a test file in the repo and runs the repo's tests, so run it where that is safe.")
    return 0


def cmd_split(args):
    split = splitter
    out = _out(args)
    try:
        doc = split.load_leads(out)
    except FileNotFoundError:
        print(f"seams: no {out / 'leads.json'}. Run `seams scan` first.", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    known = None
    if sum(map(bool, (args.gap, args.focus, args.lead_check))) > 1:
        print("seams: --gap, --focus and --lead-check are separate passes. Pick one.", file=sys.stderr)
        return 2
    if args.gap or args.focus or args.lead_check:
        reg = Path(args.root) / checker.REGISTRY
        try:
            data = checker.load(reg)
            if checker.validate_errors(data):
                raise ValueError("it does not match the schema")
        except FileNotFoundError:
            flag = "focus" if args.focus else "lead-check" if args.lead_check else "gap"
            print(f"seams: --{flag} needs a {checker.REGISTRY} from a first review.",
                  file=sys.stderr)
            return 2
        except ValueError as e:
            print(f"seams: cannot read {reg}: {e}", file=sys.stderr)
            return 2
        if not data["seams"]:
            print(f"seams: {checker.REGISTRY} records no seams yet. Run a first review first.",
                  file=sys.stderr)
            return 2
        known = data["seams"]
    if args.lead_check:
        return _split_lead_check(args, doc, out, known)
    try:
        bins = split.write(doc, args.root, out, args.max_lines, args.new_only, args.cross_area_only, known,
                           args.focus)
    except ValueError as e:
        print(f"seams: {e}", file=sys.stderr)
        return 2
    if not bins:
        print("seams: no leads are left after the filters. Nothing to review.")
        return 0
    from seams import passes
    kind = (f"focus:{args.focus}" if args.focus else "gap" if args.gap else
            "lead-only" if args.new_only or args.cross_area_only else "first")
    try:
        current = checker.load(Path(args.root) / checker.REGISTRY)
    except (OSError, ValueError):
        current = None
    passes.record_pass(out, kind, len(bins), sum(len(b["leads"]) for b in bins), current)
    total = sum(b["lines"] for b in bins)
    print(f"{len(bins)} packets in {out / 'packets'}, {total} lines of non-test code.")
    for b in bins:
        print(f"  {b['name']:40} {b['lines']:8} lines {len(b['leads']):6} leads")
    print(f"Plan and cost estimate: {out / 'plan.md'}. Start one seam-reviewer agent per packet.")
    return 0


def _split_lead_check(args, doc, out, known):
    from seams import leadcheck, passes
    if args.new_only:  # a diff scan's lead check: only the leads new since the last review
        doc = splitter.filter_leads(doc, new_only=True)
    bins = leadcheck.write(doc, args.root, out, known, keep_agreeing=args.keep_agreeing)
    if not bins:
        print("seams: every strong lead is covered by a recorded seam. Nothing to check.")
        return 0
    n = sum(len(b["leads"]) for b in bins)
    passes.record_pass(out, "lead-check", len(bins), n, {"seams": known})
    print(f"{len(bins)} lead check packets in {out / 'packets'}, {n} leads, about "
          f"${leadcheck.COST_PER_LEAD * n:.0f} with Sonnet. Plan: {out / 'plan.md'}.")
    print("Start one seam-lead-checker agent per packet, then run `seams merge`.")
    return 0


def split_focus_names():
    from seams import split
    return split.FOCUS


def cmd_merge(args):
    from seams import merge

    out = _out(args)
    if not (out / "reviews").is_dir():
        print(f"seams: no {out / 'reviews'}. Run `seams split` and the reviewers first.", file=sys.stderr)
        return 2
    proposed, errors, private, applied = merge.write(args.root, out, args.plan, args.apply)
    print(f"proposed {len(proposed['seams'])} seams: {out / 'seams.proposed.json'}")
    print(f"report: {out / 'merge-report.md'}")
    if private:
        print(f"security findings kept out of the registry: {out / 'private-findings.md'}")
    if errors:
        print(f"seams: the proposal fails the check ({len(errors)} problem(s)); see the report.",
              file=sys.stderr)
        return 1
    from seams import passes
    short = passes.triage_short(proposed)
    if short:
        print(short)
    if applied:
        print(f"wrote {checker.REGISTRY}. Run `seams check` in CI to keep it true.")
        if (out / "leads.json").exists():
            cmd_baseline(args)  # a filtered scan explains itself; the registry is written either way
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="seams", description=__doc__.splitlines()[0])
    ap.add_argument("--version", action="version", version=f"seams {checker.__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="copy the checker into a repo and start seams.json")
    p.add_argument("--root", default=".")
    p.add_argument("--checker", default=DEFAULT_CHECKER, help="where the copy goes, repo-relative")
    p.add_argument("--upgrade", action="store_true", help="replace an older or edited copy")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("check", help="fail when seams.json no longer matches the repo")
    p.add_argument("--root", default=".")
    p.add_argument("--registry")
    p.add_argument("--checker", default=DEFAULT_CHECKER, help="the repo's copy, for a version warning")
    lookup = p.add_mutually_exclusive_group()
    lookup.add_argument("--changed", nargs="+", metavar="FILE", help="list the seams these files touch")
    lookup.add_argument("--diff", metavar="REF", help="list the seams touched since the merge base with REF")
    lookup.add_argument("--staged", action="store_true", help="list the seams the staged changes touch")
    lookup.add_argument("--about", metavar="TEXT", help="list the seams that mention TEXT (for planning)")
    p.add_argument("--fail-untied", action="store_true",
                   help="exit 1 when a change leaves a copy of an untied seam alone")
    p.add_argument("--markdown", action="store_true",
                   help="with --changed, --diff or --staged: print the pull request comment")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("scan", help="find candidate seams without an agent")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="output folder (default: <root>/.seams-scan)")
    p.add_argument("--new", action="store_true",
                   help="list only leads that seams.json does not already cover")
    p.add_argument("--since", metavar="REF",
                   help="keep only leads that touch a file changed since the merge base with REF")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("split", help="group the scan's areas into one packet per reviewer agent")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--max-lines", type=int, default=splitter.DEFAULT_MAX_LINES,
                   help=f"non-test code lines per packet (default {splitter.DEFAULT_MAX_LINES})")
    p.add_argument("--new-only", action="store_true",
                   help="drop leads seams.json already covers; reviewers check leads, not whole areas")
    p.add_argument("--cross-area-only", action="store_true",
                   help="drop leads inside one area; reviewers check leads, not whole areas")
    p.add_argument("--gap", action="store_true",
                   help="a second full pass: reviewers get the seams seams.json records and hunt for the ones it misses")
    p.add_argument("--lead-check", action="store_true",
                   help="after a first review: cheap agents judge every strong lead no recorded seam covers, "
                        "and record the seams whose copies differ or share a mistake")
    p.add_argument("--keep-agreeing", action="store_true",
                   help="with --lead-check: also record seams whose copies agree today (more seams, more noise)")
    p.add_argument("--focus", choices=sorted(split_focus_names()),
                   help="a focused pass after a first review: one reviewer hunts one kind of seam across the repo "
                        "(twins: two implementations of one behavior)")
    p.set_defaults(func=cmd_split)

    p = sub.add_parser("merge", help="turn reviewer output into registry entries")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--plan", help="a merge plan JSON file. Keys: absorb, distinct, drop, rename, extend, confirm")
    p.add_argument("--apply", action="store_true", help="write the proposal to seams.json if it passes the check")
    p.set_defaults(func=cmd_merge)

    p = sub.add_parser("notes", help="write a note for each seam where agents read it")
    p.add_argument("--root", default=".")
    p.set_defaults(func=cmd_notes)

    p = sub.add_parser("apply", help="copy seams.proposed.json, hand edits and all, into seams.json")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--confirm", metavar="ID,ID",
                   help="mark these seams' drift as confirmed first: you checked that the copies differ as stated")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("verify", help="check whether seams' copies agree today, one agent per seam")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--registry", help="registry to read and update (default: <root>/seams.json)")
    p.add_argument("--risk", default="high,medium", help="risks to check, comma-separated (default: high,medium)")
    p.add_argument("--ids", help="choose among these seam ids only, comma-separated (a diff scan's new seams). "
                                 "The default selection still applies: add --all to check every one")
    p.add_argument("--all", action="store_true", help="check every seam, whatever its risk or drift")
    p.add_argument("--reading", action="store_true",
                   help="check seams in --risk whose drift was found only by reading: a second opinion")
    p.add_argument("--sample", type=int, help="check at most this many: higher risk first, random within a level")
    p.add_argument("--seed", type=int, default=0, help="seed for --sample, so a pick can be repeated")
    p.add_argument("--collect", action="store_true", help="write the checkers' results into the registry")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("rerate", help="a stronger model sets each recorded seam's risk again, one agent per packet")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--registry", help="registry to read and update (default: <root>/seams.json)")
    p.add_argument("--ids", help="re-rate these seam ids only, comma-separated (a diff scan's new seams)")
    p.add_argument("--batch", type=int, default=30, help="seams per packet (default 30)")
    p.add_argument("--collect", action="store_true", help="write the raters' risks into the registry")
    p.set_defaults(func=cmd_rerate)

    p = sub.add_parser("verdict", help="for each recorded seam, advice: guard its copies, or collapse them into one place")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--registry", help="registry to read (default: <root>/seams.json). It is never changed")
    p.add_argument("--ids", help="give verdicts for these seam ids only, comma-separated")
    from seams.verdict import BATCH
    p.add_argument("--batch", type=int, default=BATCH, help=f"seams per packet (default {BATCH})")
    p.add_argument("--collect", action="store_true", help="check the agents' verdicts and write verdicts.json")
    p.set_defaults(func=cmd_verdict)

    p = sub.add_parser("mcp", help="run the registry lookups as an MCP server on stdio, for any agent")
    p.add_argument("--root", default=".")
    p.set_defaults(func=cmd_mcp)

    p = sub.add_parser("report-miss", help="record drift between copies that no seam listed, so seamreg can learn it")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--changed", action="append", required=True, metavar="FILE", help="a copy the change updated")
    p.add_argument("--missed", action="append", required=True, metavar="FILE", help="a copy the change left behind")
    p.add_argument("--rule", required=True, help="what the copies had to keep the same")
    p.add_argument("--summary", help="the shape in general words, with no names from the repo (default: the rule)")
    p.add_argument("--shape", default="unknown", help="a short tag that groups reports (siblings, packaging, ...)")
    p.add_argument("--kind", default="unknown", choices=list(checker.KINDS) + ["unknown"])
    p.add_argument("--found-by", default="drift-fix", choices=["drift-fix", "review", "open-pass", "benchmark", "other"])
    p.add_argument("--cause", metavar="SHA", help="the commit that changed one copy and missed the other")
    p.add_argument("--fix", metavar="SHA", help="the commit that fixed the drift")
    p.add_argument("--repo", metavar="URL", help="the public repo")
    p.add_argument("--public", action="store_true", help="the repo is public: keep paths, repo and commits")
    p.add_argument("--notes")
    p.set_defaults(func=cmd_report_miss)

    p = sub.add_parser("catalog", help="rank the missed shapes no pass handles yet, from a library of miss reports")
    p.add_argument("folders", nargs="*", metavar="FOLDER", help="folders of reports (default: the library that ships with seamreg)")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("looked-at", help="list the files earlier reviewers opened, from Claude Code transcripts")
    p.add_argument("sources", nargs="+", metavar="TRANSCRIPTS", help="transcript files (.jsonl) or folders of them")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--prefix", action="append", metavar="PATH",
                   help="another absolute path the repo had in those sessions (a copy or a snapshot); repeatable")
    p.add_argument("--pass", dest="passes", action="append", metavar="KIND",
                   help="a pass those sessions ran (first, gap, focus:twins), when passes.json does not list it")
    p.set_defaults(func=cmd_looked_at)

    p = sub.add_parser("presets", help="the presets, their settings, and what each costs on this repo")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--preset", choices=list(checker.PRESETS), help="show this preset only")
    p.add_argument("--set", action="append", metavar="STEP.SETTING=VALUE",
                   help="change one setting for this run, for example lead_check.effort=xhigh")
    p.add_argument("--focus", choices=sorted(split_focus_names()), help="also price a focused pass of this kind")
    p.add_argument("--json", action="store_true", help="print JSON, for the review skill")
    p.set_defaults(func=cmd_presets)

    p = sub.add_parser("run", help="open, stop or finish the record of a paid run")
    p.add_argument("action", choices=["start", "stop", "finish"])
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--preset", choices=list(checker.PRESETS), help="with start: the preset the user chose")
    p.add_argument("--set", action="append", metavar="STEP.SETTING=VALUE", help="with start: this run's changes")
    p.add_argument("--diff", action="store_true", help="with start: a diff scan, priced on the new leads only")
    p.add_argument("--gap", action="store_true",
                   help="with start: a gap pass, priced on its review packets and the seams they add")
    p.add_argument("--focus", choices=sorted(split_focus_names()),
                   help="with start: a focused pass of this kind, priced like a gap pass")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("spend", help="the last run's spend against its estimate, open or closed")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_spend)

    p = sub.add_parser("next", help="rank the candidate next passes, each with its reason and cost")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.set_defaults(func=cmd_next)

    p = sub.add_parser("triage", help="list the drift worth fixing first, confirmed drift first")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--registry", help="registry to read (default: <root>/seams.json)")
    p.add_argument("--top", type=int, default=10, help="how many to list (default 10)")
    p.set_defaults(func=cmd_triage)

    p = sub.add_parser("tie", help="draft a test that fails when a seam's copies disagree, one agent per seam")
    p.add_argument("ids", nargs="*", metavar="ID", help="seam ids to tie")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.add_argument("--registry", help="registry to read and update (default: <root>/seams.json)")
    p.add_argument("--untied", action="store_true", help="add every seam in --risk with no full tie")
    p.add_argument("--risk", default="high,medium", help="risks for --untied, comma-separated (default: high,medium)")
    p.add_argument("--collect", action="store_true", help="add the ties the agents proved to the registry")
    p.set_defaults(func=cmd_tie)

    p = sub.add_parser("baseline", help="record the last scan's leads as reviewed, so re-scans skip them")
    p.add_argument("--root", default=".")
    p.add_argument("--out", help="the scan's output folder (default: <root>/.seams-scan)")
    p.set_defaults(func=cmd_baseline)

    p = sub.add_parser("schema", help="print the registry JSON Schema")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--settings", action="store_true",
                       help="print the schema of seams.settings.json, the saved preset, instead")
    which.add_argument("--primitives", action="store_true",
                       help="print the schema of seams.primitives.json, the map of the repo's primitives, instead")
    p.add_argument("--write", metavar="PATH", help="write it to PATH instead")
    p.set_defaults(func=cmd_schema)
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # the same as in the checker: show a character's code, do not stop
            stream.reconfigure(errors="backslashreplace")
    problem = out_problem(args)
    if problem:
        why = "" if args.command in ONLY_READ else " seams writes a .gitignore and clears folders in its output folder."
        fix = ("Pass a new or empty folder with --out, or leave --out off." if args.out else
               "Move or remove what it names, or pass a new or empty folder with --out.")
        print(f"seams: {problem}.{why} It stopped before it changed anything. {fix}", file=sys.stderr)
        return 2
    problem = link_problem(args)
    if problem:
        does = "reads" if args.command in ONLY_READ else "can write"
        print(f"seams: {problem}. `seams {args.command}` {does} there, so it stopped before it changed anything. "
              "Check what it is and where it points. Then remove it, or name the real file or folder.", file=sys.stderr)
        return 2
    folder = unread_problem(args)
    if folder:
        print(f"seams: {folder} cannot be listed, so seams cannot check it for links, and it stopped before it "
              "changed anything. Make it readable, or pass another folder with --out.", file=sys.stderr)
        return 2
    if not hasattr(args, "out"):
        return args.func(args)
    code = args.func(args)
    if args.command not in ONLY_READ:  # a command that only reads changes nothing, the mark included
        _mark(Path(args.out) if args.out else _default_out(args))  # it lists the folder before it marks it
    return code


if __name__ == "__main__":
    sys.exit(main())
