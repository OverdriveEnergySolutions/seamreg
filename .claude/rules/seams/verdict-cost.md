---
paths:
  - "src/seams/verdict.py"
  - "docs/passes.md"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'verdict-cost' (risk low): Verdict pass cost and batch: code and docs
  must agree: The verdict pass's cost per seam, the run it was measured on, and the seams per packet are the same in the code and in docs/passes.md.
  copies: src/seams/verdict.py, docs/passes.md
  tie: tests/test_verdict.py (test_the_docs_state_the_verdict_cost_the_code_uses), covers all
```
