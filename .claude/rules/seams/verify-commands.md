---
paths:
  - ".github/workflows/ci.yml"
  - "CLAUDE.md"
  - "CONTRIBUTING.md"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'verify-commands' (risk low): The commands that verify a change
  must agree: CLAUDE.md and CONTRIBUTING.md name the checks CI runs: pytest, then src/seams/check.py.
  copies: .github/workflows/ci.yml, CLAUDE.md, CONTRIBUTING.md
  tie: tests/test_own_seams.py (test_verify_commands_match_ci), covers partial
  no full tie: nothing fails if these copies drift. Update every copy. A tie is welcome but never a reason to leave a copy stale.
```
