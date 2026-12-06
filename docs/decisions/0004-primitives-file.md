# 0004: Primitives live in their own JSON file

Status: accepted
Date: 2026-12-06, in seamreg 0.4.0.

## Context

A primitive is a module, component or data definition that other code
imports. Agents should reuse one instead of writing another copy. The
registry needs a place to name each primitive and the seams whose knowledge
it holds. The copied checker rejects any field `seams.json` does not know, at
the top level and on each seam. So a new field there turns a team's CI red
until the team replaces its copy. The checker also cannot read YAML (record
0001).

## Decision

Primitives go in `primitives.json` beside `seams.json`, in JSON. A primitive
lists the ids of its seams. The link lives on the primitive, so `seams.json`
and its schema do not change. Do not add a primitives field to `seams.json`.

## Consequences

An older checker never reads the new file, so CI stays green. A checker from
0.4.0 validates the file when it exists, and every answer about a linked seam
names the primitive: the hooks, the notes, the lookups and the pull request
comment. Two files must stay in step. The check fails when a primitive names
a seam that does not exist. The format follows the idea of Kent C. Dodds'
primitives map (an id, a name, a summary, code and docs), not its files.

## Revisit if

The registry schema changes for another reason. Then one file may be simpler.
