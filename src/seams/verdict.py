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
"""
from __future__ import annotations

import collections
import json
from pathlib import Path, PurePosixPath

from seams import check

BATCH = 15
BRIEF = Path(__file__).with_name("verdict-brief.md")
PREFIX = "vd-"
VERDICTS = ("guard", "collapse")
COLLAPSE_BY = ("import", "generate")
REVERSIBLE = ("easy", "hard")
OUTPUT = "verdicts.json"
# The fields a rater writes, as the brief's Output example shows them. A guard keeps only GUARD_FIELDS.
FIELDS = ("id", "verdict", "collapse_by", "target", "target_exists", "touches", "reversible", "reason")
GUARD_FIELDS = ("id", "verdict", "reason")
OUTPUT_VERSION = 1

# The language a code file is in. A copy whose extension is not here is not code: a doc, config,
# data, SQL, a client template. Two dialects that can import each other count as one language, and so
# does a server template that calls the language's helpers (.erb, .haml, .slim, .eex).
LANGUAGE = {
    ".py": "Python", ".pyi": "Python",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "JavaScript", ".tsx": "JavaScript", ".mts": "JavaScript", ".cts": "JavaScript",
    ".vue": "JavaScript", ".svelte": "JavaScript",
    ".go": "Go", ".rb": "Ruby", ".rake": "Ruby", ".erb": "Ruby", ".haml": "Ruby", ".slim": "Ruby", ".php": "PHP", ".rs": "Rust",
    ".java": "JVM", ".kt": "JVM", ".kts": "JVM", ".scala": "JVM", ".groovy": "JVM",
    ".cs": "C#", ".swift": "Swift", ".dart": "Dart",
    ".ex": "Elixir", ".exs": "Elixir", ".heex": "Elixir", ".eex": "Elixir", ".leex": "Elixir",
    ".c": "C", ".h": "C", ".cc": "C++", ".cpp": "C++", ".hpp": "C++",
    ".sh": "Shell", ".bash": "Shell",
}


def copy_types(seam):
    """(Counter of what the copies are, True when every copy is code in one language)."""
    kinds = collections.Counter()
    for c in seam["copies"]:
        ext = PurePosixPath(c["path"]).suffix.lower()
        kinds[LANGUAGE.get(ext, f"{ext or 'no extension'} file")] += 1
    langs = {k for k in kinds if not k.endswith(" file")}
    return kinds, len(langs) == 1 and sum(kinds[k] for k in langs) == sum(kinds.values())


def _load_valid(registry_path):
    data = check.load(registry_path)
    errors = check.validate_errors(data)
    if errors:
        raise ValueError(f"{registry_path} does not match the schema: {'; '.join(errors[:3])}")
    return data


def _seam_md(i, s):
    kinds, one = copy_types(s)
    copies = ", ".join(f"`{c['path']}`" + (f" ({c['symbol']})" if c.get("symbol") else "") for c in s["copies"])
    rows = [f"### {i}. `{s['id']}`: {s['title']}", "",
            f"- Kind: {s['kind']}. Risk: {s['risk']}.",
            f"- Must agree: {s['must_agree']}",
            f"- Copies: {copies}",
            "- Copy types: " + ", ".join(f"{k} ({n})" for k, n in sorted(kinds.items()))
            + (". All code in one language." if one else ". Not all code in one language: no single import can serve every copy.")]
    if s.get("single_source"):
        rows.append("- Recorded as a single source: one module already holds most of this, and these are the copies left outside it.")
    if s.get("intentional_differences"):
        rows.append(f"- Deliberate differences: {s['intentional_differences']}")
    if s.get("ties"):
        rows.append("- Ties: " + ", ".join(f"`{t['path']}` covers {t['covers']}" for t in s["ties"]))
    if s.get("drift"):
        rows.append(f"- Drift recorded: {s['drift']['text']}")
    return "\n".join(rows) + "\n"


def write_packets(registry_path, root, out, batch=BATCH, ids=None):
    """Write verdict/packets/vd-NN.md, for every seam or only the seams in `ids`. Returns the packet paths."""
    data = _load_valid(registry_path)
    if ids is not None:
        missing = sorted(set(ids) - {s["id"] for s in data["seams"]})
        if missing:
            raise ValueError(f"no recorded seam has the id {', '.join(missing)}")
        data = {**data, "seams": [s for s in data["seams"] if s["id"] in set(ids)]}
    base = Path(out) / "verdict"
    (base / "packets").mkdir(parents=True, exist_ok=True)
    (base / "results").mkdir(exist_ok=True)
    for old in list((base / "packets").glob("*.md")) + list((base / "results").glob("*.json")):
        old.unlink()
    (base / "brief.md").write_text(BRIEF.read_text(encoding="utf-8"), encoding="utf-8")
    seams = sorted(data["seams"], key=lambda s: s["id"])
    paths = []
    for i in range(0, len(seams), batch):
        name = f"{PREFIX}{i // batch + 1:02d}"
        rows = [f"# Verdict packet {name}", "",
                f"Repo root: `{Path(root).resolve()}`",
                f"Brief: `{(base / 'brief.md').resolve()}`. Read it first and follow it exactly.",
                f"Output file: `{(base / 'results' / f'{name}.json').resolve()}`", "",
                f"## Seams ({len(seams[i:i + batch])})", ""]
        rows += [_seam_md(j, s) for j, s in enumerate(seams[i:i + batch], 1)]
        p = base / "packets" / f"{name}.md"
        p.write_text("\n".join(rows), encoding="utf-8")
        paths.append(p)
    return paths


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
    if row.get("reversible") not in REVERSIBLE:
        return f"a collapse needs reversible, one of {', '.join(REVERSIBLE)}"
    return None


def collect(registry_path, out):
    """Check the agents' verdicts and write verdicts.json. The registry is not changed.
    Returns (report lines, counts)."""
    data = _load_valid(registry_path)
    by_id = {s["id"]: s for s in data["seams"]}
    lines, counts = [], collections.Counter()
    kept = {}
    for f in sorted((Path(out) / "verdict" / "results").glob("*.json")):
        counts["files"] += 1
        try:
            rows = check.load(f)
        except (ValueError, OSError) as e:
            lines.append(f"- `{f.name}`: could not be read: {e}")
            continue
        if not isinstance(rows, list):
            lines.append(f"- `{f.name}`: not a JSON array")
            continue
        for r in rows:
            sid = r.get("id") if isinstance(r, dict) else None
            why = "unknown id" if sid not in by_id else problem(r)
            if why:
                lines.append(f"- `{f.name}`: skipped an entry ({why}): {json.dumps(r)[:160]}")
                counts["skipped"] += 1
                continue
            _, one = copy_types(by_id[sid])
            row = {k: r[k] for k in (GUARD_FIELDS if r["verdict"] == "guard" else FIELDS) if k in r}
            row["one_language"] = one
            kept[sid] = row
    rows = [kept[i] for i in sorted(kept)]
    for r in rows:
        counts[r["verdict"]] += 1
        if r["verdict"] == "collapse":
            counts[f"collapse_{r['collapse_by']}"] += 1
            counts[f"reversible_{r['reversible']}"] += 1
            if r["collapse_by"] == "import" and not r["one_language"]:
                counts["import_across_languages"] += 1
    base = Path(out) / "verdict"
    (base / OUTPUT).write_text(json.dumps({"verdicts_version": OUTPUT_VERSION, "verdicts": rows}, indent=2) + "\n",
                               encoding="utf-8")
    missing = sorted(set(by_id) - set(kept))
    counts["rated"] = len(rows)
    counts["missing"] = len(missing)
    return _report(rows, by_id, lines, missing), counts


def _report(rows, by_id, problems, missing):
    out = [f"{len(rows)} seams have a verdict: "
           f"{sum(r['verdict'] == 'guard' for r in rows)} guard, {sum(r['verdict'] == 'collapse' for r in rows)} collapse.",
           "A verdict is advice. Nothing in the repo or the registry changed.", ""]
    collapses = [r for r in rows if r["verdict"] == "collapse"]
    if collapses:
        out += ["## Collapse", ""]
        for r in sorted(collapses, key=lambda r: (r["reversible"] != "easy", r["id"])):
            new = "" if r["target_exists"] else " (a new file)"
            out += [f"- `{r['id']}` ({by_id[r['id']]['risk']} risk): by {r['collapse_by']} into `{r['target']}`{new}. "
                    f"Undo: {r['reversible']}. Touches {len(r['touches'])} file(s): "
                    + ", ".join(f"`{t}`" for t in r["touches"][:12]) + ("..." if len(r["touches"]) > 12 else ""),
                    f"  {r['reason'].strip()}"]
            if r["collapse_by"] == "import" and not r["one_language"]:
                out.append("  Check this one: the copies are not all code in one language, so one import cannot serve every copy.")
        out.append("")
    if problems or missing:
        out += ["## Problems", ""] + problems
        if missing:
            out.append(f"- No verdict ({len(missing)}): " + ", ".join(f"`{m}`" for m in missing[:40]))
    return out
