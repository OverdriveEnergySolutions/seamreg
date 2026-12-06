"""A committed schema dump and what must match it: the migrations, and code that lists a table's columns.

Rails writes db/schema.rb (or db/structure.sql) from the migrations, and CI often loads it with
`db:schema:load` instead of running every migration. So the dump is a copy of the migrations, not a
single source: a migration added without a fresh dump leaves CI on the old schema. Two kinds of lead:

- the dump and the newest migration. The dump's version must be the newest migration's, and its tables
  must hold what the migrations build.
- a code list whose names are mostly one table's columns (a serializer's excluded fields, an export's
  column list), and that table in the dump. A new column may need to join the list.
"""
from __future__ import annotations

import os
import re

from seams.scan import litsets
from seams.scan.inventory import Lead, is_test, kind_of

MIN_COLUMNS = 4     # names a list must share with one table
MIN_SHARE = 0.8     # share of the list's names that are that table's columns
MIN_RARE = 3        # shared names that are not on most tables (id, created_at, user_id)
MAX_COLUMN_LEADS = 60
SHOW = 6
_MIGRATION = re.compile(r"^(\d{14})_\w+\.rb$")
_RB_VERSION = re.compile(r"define\(\s*version:\s*([\d_]+)\s*\)")
_SQL_VERSION = re.compile(r"\('(\d{14})'\)")
_RB_TABLE = re.compile(r"^[ \t]*create_table\s+\"([\w.]+)\"([^\n]*)$", re.M)
_RB_COLUMN = re.compile(r"^[ \t]*t\.\w+\s+\"(\w+)\"", re.M)
# A table body ends at the first line that starts with `)`: pg_dump may follow it with PARTITION BY,
# INHERITS or WITH before the `;`, and column lines are always indented.
_SQL_TABLE = re.compile(r"^CREATE TABLE (?:IF NOT EXISTS )?(?:[\w\"]+\.)?\"?(\w+)\"?\s*\((.*?)^\)", re.M | re.S)
_SQL_COLUMN = re.compile(r"^[ \t]+\"?([a-z_]\w*)\"?\s+[a-z]", re.M)
_SQL_NOT_COLUMN = {"constraint", "primary", "unique", "check", "foreign", "exclude"}


def tables(path, text):
    """{table: (line, set of columns)} from a schema dump."""
    out = {}
    if path.endswith(".rb"):
        starts = list(_RB_TABLE.finditer(text))
        for i, m in enumerate(starts):
            body = text[m.end():starts[i + 1].start() if i + 1 < len(starts) else len(text)]
            body = body.split("\n  end", 1)[0]
            cols = set(_RB_COLUMN.findall(body))
            if "id: false" not in m.group(2):
                cols.add("id")
            out[m.group(1)] = (text.count("\n", 0, m.start()) + 1, cols)
    else:
        for m in _SQL_TABLE.finditer(text):
            cols = {c for c in _SQL_COLUMN.findall(m.group(2)) if c not in _SQL_NOT_COLUMN}
            out[m.group(1)] = (text.count("\n", 0, m.start()) + 1, cols)
    return out


def _version(path, text):
    """(dump version as 14 digits, its line), or (None, None)."""
    if path.endswith(".rb"):
        m = _RB_VERSION.search(text)
        found = [m] if m else []
    else:
        found = list(_SQL_VERSION.finditer(text))
    if not found:
        return None, None
    m = max(found, key=lambda x: x.group(1).replace("_", ""))
    return m.group(1).replace("_", "").ljust(14, "0")[:14], text.count("\n", 0, m.start()) + 1


def _dump_leads(inv, dump):
    folder = os.path.dirname(dump)
    migrations = sorted((m.group(1), p) for p in inv.files
                        if os.path.dirname(p) == f"{folder}/migrate"
                        for m in [_MIGRATION.match(os.path.basename(p))] if m)
    if not migrations:
        return []
    newest, newest_path = migrations[-1]
    version, line = _version(dump, inv.text(dump))
    detail = (f"{dump} is the dump of the {len(migrations)} migrations in {folder}/migrate. Its version must be "
              f"the newest migration's ({newest}), and its tables and columns must match what the migrations "
              "build. A migration added without a fresh dump leaves `db:schema:load` and CI on the old schema.")
    if version and version != newest:
        detail += f" They differ now: the dump says {version}."
    return [Lead("schema-dump", [(dump, line, None), (newest_path, 1, None)], detail, score=3.0,
                 extra={"dump": dump, "version": version, "newest_migration": newest})]


def _column_leads(inv, dump, schema):
    # A column that most tables have says nothing about which table a list names.
    common = {c for c in set().union(*(cols for _, cols in schema.values()))
              if sum(c in cols for _, cols in schema.values()) > max(2, len(schema) // 4)}
    db = os.path.dirname(dump) + "/"
    found = []
    for path in inv.read:
        if is_test(path) or kind_of(path) != "code" or path.startswith(db) or path == dump:
            continue
        for at, items in litsets.code_lists(path, inv.text(path)):
            best = None
            for table, (tline, cols) in schema.items():
                hit = items & cols
                if len(hit) < MIN_COLUMNS or len(hit) / len(items) < MIN_SHARE or len(hit - common) < MIN_RARE:
                    continue
                key = (len(hit - common), len(hit) / len(cols))
                if best is None or key > best[0]:
                    best = (key, table, tline, cols, hit)
            if best:
                found.append((path, at, items, best))
    # One lead per file: the lead check and the baseline key a lead by its kind and files, so two lists
    # in one file (one table's columns, then another's) would collapse into one and lose the second.
    by_file = {}
    for item in found:
        by_file.setdefault(item[0], []).append(item)
    leads = []
    for path, items_found in by_file.items():
        locs, parts, extra, score = [(path, None, None)], [], [], 0.0
        for _, at, items, ((rare, _), table, tline, cols, hit) in items_found:
            line = inv.line_at(path, at)
            rest = sorted(cols - items)
            if locs[0][1] is None:
                locs[0] = (path, line, None)
            locs.append((dump, tline, None))
            parts.append(f"{path}:{line} lists {len(items)} names, and {len(hit)} are columns of table `{table}` "
                         f"({dump}:{tline}). Not in the list: {', '.join(rest[:SHOW])}"
                         f"{', ...' if len(rest) > SHOW else ''}.")
            extra.append({"table": table, "line": line, "columns": sorted(hit), "not_listed": rest})
            score = max(score, round(1 + rare / 4 + len(hit) / len(items), 2))
        detail = " ".join(parts) + " A list of a table's columns must change with the table: a new column may need to join it."
        leads.append(Lead("schema-dump", locs, detail, score=score,
                          extra={"table": extra[0]["table"], "columns": extra[0]["columns"],
                                 "not_listed": extra[0]["not_listed"], "tables": extra}))
    leads.sort(key=lambda l: -l.score)
    return leads[:MAX_COLUMN_LEADS]


def find(inv):
    leads = []
    for dump in inv.dumps:
        leads += _dump_leads(inv, dump)
        schema = tables(dump, inv.text(dump))
        if schema:
            leads += _column_leads(inv, dump, schema)
    return leads
