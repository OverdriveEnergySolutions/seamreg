# 0002: Python 3.9 is the lowest version

Status: accepted
Date: 2026-11-16, in seamreg 0.1.0. Recorded 2026-12-06.

## Context

The checker runs in users' CI and hooks, on whatever Python they have (record
0001). The reason for 3.9, and not another version, was not written down.

## Decision

`pyproject.toml` sets `requires-python = ">=3.9"`. Code in `src/seams/` uses
no syntax or standard library feature newer than 3.9. CI runs the tests on
3.9 and on a newer version.

## Consequences

No `match` statements and no `tomllib`. The `setup-python` action has no 3.9
for `ubuntu-latest` any more, so CI installs it with `uv`. Python 3.9 gets no
upstream fixes since its end of life on 2025-10-31 (PEP 596).

## Revisit if

A newer feature saves real work, or users report that they run only newer
versions.
