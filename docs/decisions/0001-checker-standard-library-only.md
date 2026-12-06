# 0001: The checker uses only the standard library

Status: accepted
Date: 2026-11-16, in seamreg 0.1.0. Recorded 2026-12-06.

## Context

`seams init` copies `src/seams/check.py` into a user's repo. The user's CI
runs that copy, and the edit hook runs it on every edit. A user's CI may have
no install step, and a hook must start fast.

## Decision

`check.py` imports only the Python standard library, and nothing from the
`seams` package. Do not add a dependency to it, not even an optional one.

## Consequences

The checker runs wherever Python 3.9 runs, with no install. It cannot read
YAML. With record 0002 it cannot read TOML either, because `tomllib` starts at
Python 3.11. It checks `seams.json` against its schema with its own code.

## Revisit if

The checker needs a format that the standard library cannot read, or users
can install a package in every place the checker runs.
