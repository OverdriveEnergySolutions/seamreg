---
paths:
  - "src/seams/verdict-brief.md"
  - "src/seams/verdict.py"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'verdict-output-format' (risk medium): Verdict output format: brief and collector
  must agree: The JSON example in the verdict brief has exactly the fields and values the collector accepts, for a guard and for a collapse.
  copies: src/seams/verdict-brief.md, src/seams/verdict.py
  tie: tests/test_verdict.py (test_brief_example_matches_what_collect_accepts), covers all
```
