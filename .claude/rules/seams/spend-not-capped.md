---
paths:
  - "src/seams/spend.py"
  - "skills/seams-review/SKILL.md"
  - "docs/presets.md"
  - "README.md"
  - "docs/decisions/0003-two-presets.md"
  - "docs/decisions/README.md"
  - "bench/session.sh"
  - "bench/README.md"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'spend-not-capped' (risk medium): A paid run's spend is recorded, not capped
  must agree: Every place that says what happens when a run reaches its estimate says the same thing: spend is reported against the estimate, never capped, and the run goes on.
  copies: src/seams/spend.py, skills/seams-review/SKILL.md, docs/presets.md, README.md, docs/decisions/0003-two-presets.md, docs/decisions/README.md, bench/session.sh, bench/README.md
  tie: tests/test_own_seams.py (test_no_copy_says_a_run_stops_at_its_estimate), covers partial
  no full tie: nothing fails if these copies drift. Update every copy. A tie is welcome but never a reason to leave a copy stale.
```
