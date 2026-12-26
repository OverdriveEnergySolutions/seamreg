# Decisions

A decision record says why the code is the way it is. Write one for a decision
that spans more than one PR, or for a "no" that someone could ask again.

To add one, copy `0000-template.md` and use the next free number. Keep it to
half a page. For how the code behaves now, link to the doc that says it, so
the record does not become one more copy to keep in step.

A record is never deleted. When a new record replaces an old one, set the old
status to "superseded by NNNN" and move its line below to Superseded. An agent
reads only the records under In force.

## In force

- [0001](0001-checker-standard-library-only.md): the checker uses only the
  standard library.
- [0002](0002-python-3-9-floor.md): Python 3.9 is the lowest version.
- [0003](0003-two-presets.md): two presets, with model and effort enforced and
  spend recorded, not capped.
- [0004](0004-primitives-file.md): primitives live in their own JSON file, so
  the registry schema does not change.

## Superseded

None yet.
