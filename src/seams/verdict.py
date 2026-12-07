"""Verdicts: for each recorded seam, should its copies stay apart behind a guard, or collapse into one place?

A seam is guarded when its copies must stay separate: a client and a server in two languages, a doc
that describes the code, a file that must stand alone. The registry, its ties and its hooks keep the
copies in step. A seam collapses when the copies are an accident of how the code grew: one module, or
one generated source, could hold the knowledge, and every copy would read it from there.

A verdict is advice. This pass changes no code and does not change the registry. It writes
verdict/verdicts.json beside the scan's other output, and a report that names, for each collapse, the
target, the files it touches and how easy it is to undo.

    seams verdict              packets of seams, one seam-verdict-rater agent each
    seams verdict --collect    check the agents' verdicts and write verdicts.json and the report

Before an agent reads a seam, the packet says which kinds of file its copies are in. Only copies that
are all code in one language can import one module. Other seams can still collapse, but only by
generating the other copies from one source, which is a bigger change.

A result file is paid work, so nothing here deletes one, nor a packet a rater may still read. A new set
of packets continues the numbering
of the last one, and the collect step reads every result, the newest last. So `--ids` can rate one
seam again and keep every other verdict. The results are on this machine only. When git tracks a file
in the folder, the repo brought it along and no rater here wrote it, so both steps stop.
"""
from __future__ import annotations

import collections
import json
import os
import re
import subprocess
import unicodedata
from pathlib import Path, PurePosixPath

from seams import check
from seams.scan import MARK
from seams.scan.inventory import kind_of

BATCH = 15
BRIEF = Path(__file__).with_name("verdict-brief.md")
PREFIX = "vd-"
VERDICTS = ("guard", "collapse")
COLLAPSE_BY = ("import", "generate")
REVERSIBLE = ("easy", "hard")
OUTPUT = "verdicts.json"
LAST_RUN = "last-run.txt"  # the packets the newest `seams verdict` wrote, one name a line
# The fields a rater writes, as the brief's Output example shows them. A guard keeps only GUARD_FIELDS.
FIELDS = ("id", "verdict", "collapse_by", "target", "target_exists", "touches", "reversible", "reason")
GUARD_FIELDS = ("id", "verdict", "reason")
OUTPUT_VERSION = 1
# Dollars per seam with Opus at medium effort, and the run it was measured on. docs/passes.md repeats both,
# and tests/test_verdict.py checks that it does.
COST = 0.025
COST_RUN = "265 seams on three repos, seamreg, dawarich and plausible, one run each, $6.62"

# The language a code file is in. A copy that the scan knows as a doc, config, SQL or HTML is not code
# here. Any other extension is an unknown type, and the packet says so. Two dialects that can import each other count as one language, and so
# does a server template that calls the language's helpers (.erb, .haml, .slim, .eex, .razor, .ejs, .twig). C, C++ and
# Objective-C include the same headers.
LANGUAGE = {
    ".py": "Python", ".pyi": "Python",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "JavaScript", ".tsx": "JavaScript", ".mts": "JavaScript", ".cts": "JavaScript",
    ".vue": "JavaScript", ".svelte": "JavaScript", ".astro": "JavaScript",
    ".ejs": "JavaScript", ".pug": "JavaScript", ".njk": "JavaScript",
    ".go": "Go", ".rb": "Ruby", ".rake": "Ruby", ".erb": "Ruby", ".haml": "Ruby", ".slim": "Ruby", ".php": "PHP", ".twig": "PHP", ".rs": "Rust",
    ".java": "JVM", ".kt": "JVM", ".kts": "JVM", ".scala": "JVM", ".groovy": "JVM",
    ".cs": "C#", ".cshtml": "C#", ".razor": "C#", ".swift": "Swift", ".dart": "Dart",
    ".ex": "Elixir", ".exs": "Elixir", ".heex": "Elixir", ".eex": "Elixir", ".leex": "Elixir",
    ".c": "C family", ".h": "C family", ".cc": "C family", ".cpp": "C family", ".cxx": "C family",
    ".hpp": "C family", ".hh": "C family", ".hxx": "C family", ".m": "C family", ".mm": "C family",
    ".lua": "Lua", ".pl": "Perl", ".pm": "Perl", ".r": "R",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell",
}


def copy_types(seam, repo):
    """(Counter of what the copies' files are, whether every file is code in one language).
    The second is True, False, or None when a file's type is unknown and the rest do not settle it.
    `repo` is a check.Repo: a copy can be a glob, and only the files it matches say what it is."""
    kinds, langs, not_code, unknown = collections.Counter(), set(), False, False
    for c in seam["copies"]:
        for path in repo.resolve(c["path"])[0] or [c["path"]]:
            ext = PurePosixPath(path).suffix.lower()
            label = LANGUAGE.get(ext)
            if label:
                langs.add(label)
            elif ext in DATA:  # code in most languages imports or loads it, so it may serve as the one place
                label, unknown = f"{ext} file", True
            elif kind_of(path) in ("doc", "config") or ext == ".sql":
                label, not_code = f"{ext or 'no extension'} file", True
            else:
                # Such as .html, which can be a Django, Jinja or Angular template, so code's own copy.
                label, unknown = f"{ext or 'no extension'} file of unknown type", True
            kinds[label] += 1
    if not_code or len(langs) > 1:
        return kinds, False
    return kinds, None if unknown else True


DATA = (".json", ".jsonc", ".yaml", ".yml", ".toml")


ONE_LANGUAGE = {
    True: "All code in one language.",
    False: "Not all code in one language: no single import can serve every copy.",
    None: "Not every type is known: look at the files to see whether one import can serve every copy.",
}


def _refuse_tracked(base, root):
    """Raise ValueError when git tracks a file in `base`: the repo shipped it, and it may pose as a result.

    git runs from the root, never from `base`. A repo can ship a folder that looks like a git repo of its
    own, and git would then run the commands its config names. When git cannot answer, this stops too.
    It asks git also when the folder does not exist yet, so a run that --collect could never read stops
    before any paid rater starts."""
    top = next((d for d in (Path(root).resolve(), *Path(root).resolve().parents) if (d / ".git").exists()), None)
    real = Path(os.path.realpath(base))
    if top is None or (real != top and top not in real.parents):
        return  # no git here, or the folder is outside the repo, so the repo cannot have shipped it
    try:
        run = subprocess.run(["git", "-c", "safe.bareRepository=explicit", "-c", "core.fsmonitor=false",
                              "-C", str(top), "ls-files", "-z"], capture_output=True, timeout=60)
        failed = run.stderr.decode("utf-8", "replace").strip()[:200] if run.returncode else None
    except FileNotFoundError:
        raise ValueError(f"{top} is a git repo, but this machine has no git command, so seams cannot tell whether "
                         f"the repo shipped {base}. Install git, then run this again. No rater has started") from None
    except (OSError, subprocess.TimeoutExpired) as e:
        failed = str(e)
    if failed is not None:
        raise ValueError(f"git could not say whether the repo shipped {base}: {failed or 'no message'}. Fix what git "
                         "says (for a folder another user owns, git's safe.directory setting), then run this again. "
                         "No rater has started")
    # Compared here, not by git: on some disks .Seams-Scan is the same folder, and so is an accented name
    # written another way. A submodule is one entry, so an entry above the folder counts as well.
    def same(path):
        return unicodedata.normalize("NFC", path.casefold()) + "/"
    here = same(real.relative_to(top).as_posix())
    tracked = [f for f in os.fsdecode(run.stdout).split("\0") if f and (same(f).startswith(here) or here.startswith(same(f)))]
    if tracked:
        raise ValueError(f"git tracks {len(tracked)} file(s) in {base}, such as {ascii(tracked[0])}. seams never commits that "
                         "folder, so they may not be verdicts you paid for. Look at them, remove the folder, and run "
                         "`seams verdict` again")


def _write(path, text):
    """Write `text`, encoded first, so a character UTF-8 cannot hold never leaves an empty file."""
    path.write_bytes(text.encode("utf-8", "backslashreplace"))


def _load_valid(registry_path):
    data = check.load(registry_path)
    errors = check.validate_errors(data)
    if errors:
        raise ValueError(f"{registry_path} does not match the schema: {'; '.join(errors[:3])}")
    return data


def _seam_md(i, s, repo, prims):
    kinds, one = copy_types(s, repo)
    copies = ", ".join(f"`{c['path']}`" + (f" ({c['symbol']})" if c.get("symbol") else "") for c in s["copies"])
    rows = [f"### {i}. `{s['id']}`: {s['title']}", "",
            f"- Kind: {s['kind']}. Risk: {s['risk']}.",
            f"- Must agree: {s['must_agree']}",
            f"- Copies: {copies}",
            "- Copy types: " + ", ".join(f"{k} ({n})" for k, n in sorted(kinds.items()))
            + f". {ONE_LANGUAGE[one]}"]
    if s["id"] in prims:
        p = prims[s["id"]]
        rows.append(f"- Primitive: {p['name']} ({', '.join(f'`{c}`' for c in p['code'])}). The repo names it as the one "
                    "place meant to hold this. If you choose collapse, use it as the target, or say in the reason why not.")
    if s.get("single_source"):
        rows.append("- Recorded as a single source: one module already holds most of this, and these are the copies left outside it.")
    if s.get("intentional_differences"):
        rows.append(f"- Deliberate differences: {s['intentional_differences']}")
    if s.get("ties"):
        rows.append("- Ties: " + ", ".join(f"`{t['path']}` covers {t['covers']}" for t in s["ties"]))
    if s.get("drift"):
        rows.append(f"- Drift recorded: {s['drift']['text']}")
    return "\n".join(rows) + "\n"


def _number(path):
    """The number in a packet's or result's name, or 0."""
    m = re.fullmatch(re.escape(PREFIX) + r"(\d+)", path.stem)
    return int(m.group(1)) if m else 0


def write_packets(registry_path, root, out, batch=BATCH, ids=None):
    """Write verdict/packets/vd-NN.md, for every seam or only the seams in `ids`. Returns (packet paths, seams in them)."""
    if batch < 1:
        raise ValueError("--batch must be 1 or more")
    data = _load_valid(registry_path)
    own = os.path.realpath(registry_path) == os.path.realpath(Path(root) / check.REGISTRY)
    bad = check.primitives_errors(root, data, links=own)
    if bad:  # the packets would leave the primitives out, or name one that is gone, and the raters cost money
        raise ValueError(f"fix {check.PRIMITIVES} first: {'; '.join(bad[:3])}")
    if ids is not None:
        if not ids:
            raise ValueError("--ids names no seam")
        missing = sorted(set(ids) - {s["id"] for s in data["seams"]})
        if missing:
            raise ValueError(f"no recorded seam has the id {', '.join(missing)}")
        data = {**data, "seams": [s for s in data["seams"] if s["id"] in set(ids)]}
    base = Path(out) / "verdict"
    _refuse_tracked(base, root)
    (base / "packets").mkdir(parents=True, exist_ok=True)
    (base / "results").mkdir(exist_ok=True)
    # The packets hold this machine's paths. A run that skipped `seams scan` may have no ignore above them.
    (base / ".gitignore").write_bytes(MARK.encode())
    packets = list((base / "packets").glob("*.md"))
    # Earlier packets stay: a rater from the last run may not have read its packet yet. The new ones
    # continue the numbering, and the command names them.
    last = max((_number(p) for p in packets + list((base / "results").glob("*.json"))), default=0)
    (base / "brief.md").write_text(BRIEF.read_text(encoding="utf-8"), encoding="utf-8")
    seams = sorted(data["seams"], key=lambda s: s["id"])
    # The map belongs to the root's own registry: its seam ids mean nothing in another one.
    repo, prims, paths = check.Repo(root), check.primitives_for(root) if own else {}, []
    for i in range(0, len(seams), batch):
        name = f"{PREFIX}{last + i // batch + 1:02d}"
        rows = [f"# Verdict packet {name}", "",
                f"Repo root: `{Path(root).resolve()}`",
                f"Brief: `{(base / 'brief.md').resolve()}`. Read it first and follow it exactly.",
                f"Output file: `{(base / 'results' / f'{name}.json').resolve()}`", "",
                f"## Seams ({len(seams[i:i + batch])})", ""]
        rows += [_seam_md(j, s, repo, prims) for j, s in enumerate(seams[i:i + batch], 1)]
        p = base / "packets" / f"{name}.md"
        _write(p, "\n".join(rows))
        paths.append(p)
    # Earlier packets stay in the folder, so the collect step reads this list to tell the last run's results.
    if paths:
        _write(base / LAST_RUN, "".join(f"{p.stem}\n" for p in paths))
    return paths, len(seams)


def problem(row):
    """Why one verdict row is unusable, or None when it is sound."""
    if not isinstance(row, dict):
        return "not an object"
    if row.get("verdict") not in VERDICTS:
        return f"verdict must be one of {', '.join(VERDICTS)}"
    if not isinstance(row.get("reason"), str) or not row["reason"].strip():
        return "no reason"
    if row["verdict"] == "guard":
        return None
    if row.get("collapse_by") not in COLLAPSE_BY:
        return f"a collapse needs collapse_by, one of {', '.join(COLLAPSE_BY)}"
    if not isinstance(row.get("target"), str) or not row["target"].strip():
        return "a collapse needs a target: the file that would hold the knowledge"
    if not isinstance(row.get("target_exists"), bool):
        return "a collapse needs target_exists, true or false"
    touches = row.get("touches")
    if not isinstance(touches, list) or not touches or not all(isinstance(t, str) and t for t in touches):
        return "a collapse needs touches: the files it changes"
    for path in [row["target"], *touches]:
        why = check.path_problem(path) or ("starts or ends with a space" if path != path.strip() else None)
        try:
            os.fsencode(path)
        except UnicodeError:
            why = why or "holds a character no file name here can hold"
        if why:
            return f"the path '{path}' {why}"
    if row.get("reversible") not in REVERSIBLE:
        return f"a collapse needs reversible, one of {', '.join(REVERSIBLE)}"
    return None


def collect(registry_path, root, out):
    """Check the agents' verdicts, from every run, and write verdicts.json. A later run's verdict
    replaces an earlier one. The registry is not changed. Returns (report lines, counts)."""
    data = _load_valid(registry_path)
    base = Path(out) / "verdict"
    if not (base / "results").is_dir():
        raise ValueError(f"no {base / 'results'}. Run `seams verdict` first, or pass the --root and --out it ran with.")
    _refuse_tracked(base, root)
    by_id = {s["id"]: s for s in data["seams"]}
    repo = check.Repo(root)
    lines, counts = [], collections.Counter()
    kept, source, corrected, bad = {}, {}, {}, {}
    for f in sorted((base / "results").glob("*.json"), key=lambda p: (_number(p), p.name)):
        counts["files"] += 1
        try:
            rows = check.load(f)
        except (ValueError, OSError, RecursionError) as e:
            lines.append(f"- `{f.name}`: could not be read: {type(e).__name__ if isinstance(e, RecursionError) else e}")
            continue
        if not isinstance(rows, list):
            lines.append(f"- `{f.name}`: not a JSON array")
            continue
        for r in rows:
            sid = r.get("id") if isinstance(r, dict) else None
            why = "unknown id" if not isinstance(sid, str) or sid not in by_id else problem(r)
            if why:
                text = f"- `{f.name}`: skipped an entry ({why}): {json.dumps(r)[:160]}"
                if why == "unknown id":
                    lines.append(text)
                else:  # a later good row for this seam clears it
                    bad.setdefault(sid, []).append(text)
                counts["skipped"] += 1
                continue
            _, one = copy_types(by_id[sid], repo)
            row = {k: r[k] for k in (GUARD_FIELDS if r["verdict"] == "guard" else FIELDS) if k in r}
            row["one_language"] = one
            folder = next((p for p in [row.get("target"), *row.get("touches", [])]
                           if row["verdict"] == "collapse" and os.path.isdir(repo.root / p)), None)
            if folder is not None:
                bad.setdefault(sid, []).append(f"- `{f.name}`: skipped an entry ('{folder}' is a folder, not a file): "
                                               f"{json.dumps(r)[:160]}")
                counts["skipped"] += 1
                continue
            bad.pop(sid, None)
            if row["verdict"] == "collapse" and row["target"] not in row["touches"]:
                row["touches"] = [row["target"], *row["touches"]]  # the brief counts the target as a file it touches
            if row["verdict"] == "collapse":  # the repo knows this better than the rater
                row["target_exists"] = repo.is_regular(row["target"])
                if row["target_exists"] != r["target_exists"]:
                    corrected[sid] = f"- `{sid}`: the rater said the target `{row['target']}` " + (
                        "is a new file, but it exists." if row["target_exists"] else
                        "exists, but it does not. Check the verdict.")
                else:
                    corrected.pop(sid, None)
            else:
                corrected.pop(sid, None)
            kept[sid], source[sid] = row, f.stem
    rows = [kept[i] for i in sorted(kept)]
    for r in rows:
        counts[r["verdict"]] += 1
        if r["verdict"] == "collapse":
            counts[f"collapse_{r['collapse_by']}"] += 1
            counts[f"reversible_{r['reversible']}"] += 1
            if r["collapse_by"] == "import" and r["one_language"] is False:
                counts["import_across_languages"] += 1
    (base / OUTPUT).write_text(json.dumps({"verdicts_version": OUTPUT_VERSION, "verdicts": rows}, indent=2) + "\n",
                               encoding="utf-8")
    missing = sorted(set(by_id) - set(kept))
    counts["rated"] = len(rows)
    counts["missing"] = len(missing)
    try:
        current = set((base / LAST_RUN).read_text(encoding="utf-8").split())
    except OSError:  # a folder an older seams wrote: every packet in it is from the last run
        current = {p.stem for p in (base / "packets").glob("*.md")}
    earlier = sorted(sid for sid, stem in source.items() if stem not in current)
    counts["earlier"] = len(earlier)
    lines += [text for i in sorted(bad) for text in bad[i]]
    lines += [corrected[i] for i in sorted(corrected)]
    return _report(rows, by_id, lines, missing, earlier), counts


def _report(rows, by_id, problems, missing, earlier):
    out = [f"{len(rows)} seams have a verdict: "
           f"{sum(r['verdict'] == 'guard' for r in rows)} guard, {sum(r['verdict'] == 'collapse' for r in rows)} collapse.",
           "A verdict is advice. Nothing in the repo or the registry changed."]
    if earlier:
        out.append(f"From an earlier run ({len(earlier)}), so the code may have changed since: "
                   + ", ".join(f"`{i}`" for i in earlier[:40]) + ("..." if len(earlier) > 40 else ""))
    out.append("")
    collapses = [r for r in rows if r["verdict"] == "collapse"]
    if collapses:
        out += ["## Collapse", ""]
        for r in sorted(collapses, key=lambda r: (r["reversible"] != "easy", r["id"])):
            new = "" if r["target_exists"] else " (a new file)"
            out += [f"- `{r['id']}` ({by_id[r['id']]['risk']} risk): by {r['collapse_by']} into `{r['target']}`{new}. "
                    f"Undo: {r['reversible']}. Touches {len(r['touches'])} file(s): "
                    + ", ".join(f"`{t}`" for t in r["touches"][:12]) + ("..." if len(r["touches"]) > 12 else ""),
                    f"  {r['reason'].strip()}"]
            if r["collapse_by"] == "import" and r["one_language"] is False:
                out.append("  Check this one: the copies are not all code in one language, so one import cannot serve every copy.")
        out.append("")
    if problems or missing:
        out += ["## Problems", ""] + problems
        if missing:
            out.append(f"- No verdict ({len(missing)}): " + ", ".join(f"`{m}`" for m in missing[:40]))
    return out
