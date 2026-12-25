# seamreg

seamreg keeps a registry, `seams.json`, of the places in a codebase that must
change together. It warns coding agents about them before they edit. It ships
as a Claude Code plugin (`skills/`, `agents/`, `hooks/`) and a Python command,
`seams` (`src/seams/`).

## Verify a change

    uv run pytest -q
    uv run python src/seams/check.py

CI runs both, on Python 3.9 and on a newer version. Put the output in the PR.

## Rules that no test checks

- `src/seams/check.py` uses only the standard library and runs on Python 3.9.
  Users copy it into their repos. See `docs/decisions/`, records 0001 and 0002.
- A claim about cost or quality names its runs: the repos, model, effort,
  number of runs and cost. Say when a change was designed on the repo it was
  measured on.
- Do not start a paid run (a review, a pass, a bench run) without a yes from
  the person. Costs: `docs/presets.md`, `docs/passes.md`, `bench/README.md`.
- Use plain English and short sentences in every doc, skill and brief. No em
  or en dashes.
- Never merge a PR. Ask before a push: this repo is public.

## Where things are

- `src/seams/`: the command. `check.py` is the checker that users copy.
- `skills/` and `agents/`: the plugin's skills and reviewer agents.
- `bench/`: the benchmark harness. Read `bench/README.md` first.
- `docs/`: concepts, usage, passes, presets and benchmarks.
- `docs/decisions/`: why the code is the way it is. Read before a big change.
- `CONTRIBUTING.md`: how to report a miss, and the rules the code keeps.
- `REVIEW.md`: which review a PR gets, what blocks it, and when to stop.
- `RELEASING.md`: the version rule and the release steps. Only a release PR
  changes the version.

## This repo's own seams

`seams.json` lists this repo's seams, and `.claude/rules/seams/` holds a note
for each. When you change one copy, change the others or say why not. A new
doc that repeats a command or a format is a new copy: add it to the seam. When
you find a copy that no seam lists, run `seams report-miss`.

## A pull request

Fill every section of `.github/pull_request_template.md`. The Friction section
is one line, and "Nothing to report" is a valid answer.
