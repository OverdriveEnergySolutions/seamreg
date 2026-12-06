# Verdict brief

Your packet lists seams from this repo's registry: knowledge kept in two or more files that must agree.
For each seam, decide one thing. Must the copies stay apart, so the registry guards them? Or are they
copies by accident, so one place could hold the knowledge and every copy could read it from there?

**Read only.** Your output file is the only file you write. Do not edit the repo or its git state, and
do not run its code. Stay inside the repo root, plus your packet, this brief and your output file.

## The two verdicts

- **guard**: the copies must stay separate. Keep the seam, its ties and its warnings. Typical reasons:
  - The copies run in different programs that ship apart, such as a server and a mobile app, or two
    services, and no build step joins them.
  - A copy is text for people or for another tool: a doc, a help page, a config file in a format that
    tool reads, a migration that must stay as it was written.
  - A copy must stand alone by design: a script that is copied into other repos, a file that may not
    import the rest of the code. Look for a comment or a doc that says so.
  - Joining the copies would add a dependency that the code avoids on purpose, such as a low layer that
    would import a high one.
- **collapse**: one place could hold the knowledge, and the copies only grew apart. Two ways:
  - **import**: one module that every copy imports. Only for copies that are code in one language and
    one build. The packet says when the copies are not all code in one language. Then no single import
    can serve every copy.
  - **generate**: one source file, and a build step or a script that writes the other copies from it,
    with a check that the written copies are fresh. Use this for a list a server and its client both
    need in two languages, or a doc table that must match a code list.

A family seam ("every handler checks the caller's role") can collapse too: into one wrapper, base class
or middleware that every member uses, so a new member gets the rule by default.

Deliberate differences are not a third verdict. When the copies differ on purpose, ask whether one
place can hold the shared part and pass the difference in, such as a parameter for each database's
placeholder syntax. If it can, the verdict can still be collapse: say how the difference survives. If
the differences are most of the knowledge, the verdict is guard.

A seam recorded as a single source already has one place for most of the knowledge. Judge only the
copies left outside it.

## For each seam

1. Read its must_agree, copies and copy types. Open the copies where you need to, and look at how
   each one is used: who imports it, how it ships, and what reads it.
2. Look for a module that already holds part of the knowledge, such as a constants file, a shared
   package or an enum. Search with Grep and Glob before you propose a new file.
3. Decide. Choose collapse only when you can name the target: the file that would hold the knowledge,
   an existing one or a new path. If you cannot name it, the verdict is guard.
4. For a collapse, list in `touches` every file the change would edit or create, the target included.
   Then say if it is easy to undo:
   - **easy**: the change replaces copies with an import or a generated file. Reverting the commit
     restores the old state. No public API, wire format, stored data or published package changes.
   - **hard**: the change alters a public API, a wire format, a database or stored data, a package
     other repos use, or files another team owns.
5. Give one sentence of reason. For guard, name the boundary. For collapse, name what every copy would
   read and from where.

Do not choose collapse because it is tidier. Choose it when the copies have no reason to be apart.

## Output

Write a JSON array to your output file, one object per seam in the packet, in packet order:

```json
[
  {"id": "order-status-names", "verdict": "collapse", "collapse_by": "import",
   "target": "app/orders/status.py", "target_exists": true,
   "touches": ["app/orders/status.py", "app/orders/views.py", "app/reports/export.py"],
   "reversible": "easy",
   "reason": "Both modules are in one Python package and can import the status list from status.py, which already holds three of the five names."},
  {"id": "api-invoice-shape", "verdict": "guard",
   "reason": "The server and the mobile app ship apart, and nothing generates the app's types from the server."}
]
```

A guard needs only `id`, `verdict` and `reason`. Use each seam's id exactly as the packet gives it.
After you write the file, read it back and make sure it parses as JSON.

## Final reply

Under 100 words: the output path, how many seams you marked collapse, and how many of those are easy
to undo.
