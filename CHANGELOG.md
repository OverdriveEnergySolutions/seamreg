# Changelog

What a user notices in each release, newest first. [RELEASING.md](RELEASING.md) says what each version step
means, and [docs/usage.md](docs/usage.md#pin-or-update-a-release) says how to update.

## 0.4.1

The first release with a tag. The changes are against version 0.3.0, which was on main from 2026-11-23 and
never had a tag. Main also stated 0.4.0 for a time, with no tag. If your command, plugin or copied checker says
0.4.0, it may lack some of the changes below, so update all three.

**Breaking**

- seams refuses links in its output folder, and a `seams.json` link that leads outside the repo when a command
  writes to it. If your `.seams-scan` is a link on purpose, pass the real folder with `--out`. (#8)
- A folder you name with `--out` must be new, empty, or one that seams made. The refusal says what to do for a
  folder that an older version made. (#12, #13)

**New**

- `seams.primitives.json`, an optional map of the modules that other code should reuse. The checker validates
  it. The hooks, notes, lookups and pull request comment name the module to reuse. Replace your copied checker
  before you add this file and write notes. The format of `seams.json` does not change. (#14)
- The planning text for `CLAUDE.md` or `AGENTS.md` (the snippet `agent-instructions.md`) tells agents to read that
  map before they build. If you use the map, paste the new text over the old. (#14)
- `seams verdict`, a paid pass that says for each seam if its copies must stay apart or could live in one
  place. (#5)
- The scan reads committed schema dumps and Ruby word arrays, and finds files that skip a guard most others
  call. (#3)
- The Stop hook also reports broken settings, a broken map and stale notes. (#14)

**Fixed**

- `seams spend` shows the last run after it closes. (#10)
- `seams rerate`, `seams verify` and `seams tie` with `--collect` now fail when there are no results to
  collect. (#13)
- An agent's cost stays in the run that was open when the agent started, also when it ends after a new run
  opened. `seams run start` never waits for it. The plugin has a new `SubagentStart` hook for this, so update the
  plugin and the command together. Known limits are in #18. (#11)
- The pull request comment shows emphasis marks, backslashes, brackets and dollar signs in registry text as typed.
  Bold and links in that text no longer render. Code spans still do. Replace your copied checker. (#19)
