---
paths:
  - "src/seams/spend.py"
  - "hooks/hooks.json"
  - "skills/seams-review/SKILL.md"
  - "docs/presets.md"
  - "docs/decisions/0003-two-presets.md"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'effort-hook-behavior' (risk medium): What the model and effort hook refuses
  must agree: The docs and the review skill say what the start hook really refuses, what it lets through, and what it does when CLAUDE_CODE_EFFORT_LEVEL is set.
  copies: src/seams/spend.py, hooks/hooks.json, skills/seams-review/SKILL.md, docs/presets.md, docs/decisions/0003-two-presets.md
  known drift (confirmed, 2026-12-06): The module docstring of src/seams/spend.py says any hook error leaves the call allowed, but a run record that stays locked refuses the start (the TimeoutError branch). skills/seams-review/SKILL.md says CLAUDE_CODE_EFFORT_LEVEL overrides every preset effort, and does not say that the hook then refuses the start.
  no full tie: nothing fails if these copies drift. Update every copy. A tie is welcome but never a reason to leave a copy stale.
```
