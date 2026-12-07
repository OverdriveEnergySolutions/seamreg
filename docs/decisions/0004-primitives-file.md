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

Primitives go in `seams.primitives.json` beside `seams.json`, in JSON. A primitive
lists the ids of its seams. The link lives on the primitive, so `seams.json`
and its schema do not change. Do not add a primitives field to `seams.json`.
The name starts with `seams.`, like `seams.settings.json`, because a repo can
already have its own `primitives.json`, such as a file of design tokens.

## Consequences

An older checker never reads the new file, so adding it does not turn CI red.
The notes are the exception: `seams notes` from 0.4.0 puts the primitive in the
note of a linked seam, and an older copy then calls that note out of date. So
replace the copy first, with `seams init --upgrade`. `seams notes` finds the
copy and warns when the versions differ. A checker from 0.4.0 validates the file when it exists.
The hooks, the notes, the lookups and the pull request comment name the
primitive when they name a linked seam. Two files must stay in step. The check
fails when a primitive names a seam that does not exist. The format follows the
idea of Kent C. Dodds' primitives map (an id, a name, a summary, code and
docs), not its files.

## Revisit if

The registry schema changes for another reason. Then one file may be simpler.
