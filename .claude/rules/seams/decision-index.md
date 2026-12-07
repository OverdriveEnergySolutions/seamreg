---
paths:
  - "docs/decisions/README.md"
  - "docs/decisions/0*.md"
  - "docs/decisions/0001-checker-standard-library-only.md"
  - "docs/decisions/0002-python-3-9-floor.md"
  - "docs/decisions/0003-two-presets.md"
  - "docs/decisions/0004-primitives-file.md"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'decision-index' (risk low): Decision records and their index
  must agree: Each record in docs/decisions/ is listed once in its README, under In force or Superseded to match its Status line.
  copies: docs/decisions/README.md, docs/decisions/0*.md, docs/decisions/0001-checker-standard-library-only.md, docs/decisions/0002-python-3-9-floor.md, docs/decisions/0003-two-presets.md, docs/decisions/0004-primitives-file.md
  tie: tests/test_own_seams.py (test_decision_index_matches_records), covers all
```
