---
paths:
  - "src/seams/check.py"
  - "schema/seams.primitives.schema.json"
---
<!-- Generated from seams.json by seams_check.py --notes. Edit seams.json, not this text. -->

The file you opened holds a copy of knowledge that other files must match. When you plan or make a change here, include the other copies, or say why they must differ.

```
seam 'primitives-schema' (risk medium): Primitives schema: checker spec and published file
  must agree: The published primitives JSON Schema is the exact output of the checker's PRIMITIVES_SCHEMA.
  copies: src/seams/check.py, schema/seams.primitives.schema.json
  primitive: The checker (src/seams/check.py) is the one place meant to hold this. Use it: from seams import check. Never import the seams package from check.py (record 0001). The copies listed may not be all of them: search for other code that repeats this knowledge, and point it at the primitive too.
  tie: tests/test_primitives.py (test_committed_primitives_schema_matches_generated), covers all
```
