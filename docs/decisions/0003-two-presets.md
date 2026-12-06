# 0003: Two presets, with model and effort enforced

Status: accepted
Date: decided 2026-11-21, merged 2026-11-23 in PR #2. Recorded 2026-12-06.

## Context

A new user could not tell what a run would cost or buy. The model and effort
of each step lived in agent files and skill text. On 2026-11-20 a lead check
took max effort from its session and cost $129.54, where the same check at
high effort cost about $4.

## Decision

Two presets, standard and all-in. `src/seams/presets.py` holds the one
definition of each, and `docs/presets.md` explains them. A plugin hook refuses
an agent that does not name its step's model and effort. Spend is recorded
against the estimate, not capped. There is no cheaper preset: a lead check
with no review kept every copy in step in 16 of 36 runs, against 13 with no
registry.

## Consequences

The hook catches a call that names the wrong model or effort before it costs
money. It does not catch every case: `docs/presets.md` lists its limits. A run
can cost more than its estimate, and the skill reports that and goes on. A
first run costs about $30 on a 555-file repo, which some users will not pay.

## Revisit if

A cheaper configuration passes the prevention replay test against no registry
and a reviewed registry (`CONTRIBUTING.md`, section 5).
