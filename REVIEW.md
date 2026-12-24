# Reviewing a pull request

This file says which changes get a review, what blocks a merge, and when to
stop. The maintainer starts each review, or says yes to it. The maintainer
merges.

## Which review

Use the first row that fits. CI must be green before a review starts.

| Change | Review |
|---|---|
| Typos, wording, a rename, tests only | None |
| Code that writes, moves or deletes files, runs git, or collects paid results. Any one-way door | `/code-review max` first, `/code-review high` for later rounds |
| Other code, hooks, skills and agent briefs | `/code-review high` |
| Docs that say what a command or hook does, or give a cost or a result | `/code-review high` |

A review by the session that wrote the change does not count.

## What blocks

The reviewer's grade does not decide this. A finding blocks when the change
causes one of these, makes it worse, or claims to fix it and does not:

- **A write outside seams' own folder**, or any change to a user's file that
  the user did not ask for. Example: a scan with `--out docs` replaced
  `docs/.gitignore`.
- **Lost results that somebody paid for.** Example: one bad row stopped
  the verdict pass and lost every verdict.
- **A check that reports success when it failed.** Example: the Stop hook
  let a hand edit through that CI rejects.
- **A security hole**, such as a scanned repo that makes seams run a command.
- **A break in normal use:** a crash, a refusal or a false failure in
  something that works on main.
- **A false claim** in the docs about behavior, cost or a result.

## What happens to the rest

Do not fix it in this PR. New code needs a new review. Write one line for each
finding in the PR's Verification section. If it is worth a fix, open one issue
for the PR and name it on the Cleanup line. A bug that is already on main gets
its own issue. Report a security hole as `CONTRIBUTING.md` says, never in a
public issue or PR.

## When to stop

A round is one review of the whole change. Rounds before the PR opens count.

1. **Stop when a round finds nothing that blocks.** The PR is ready to merge.
2. **If a round finds something that blocks,** fix only that, then run the next
   round. Give the reviewer the list of earlier findings.
3. **If the finding is in the last round's fix,** do not patch the patch. Undo
   the fix, or replace it with a simpler rule, and say which in the PR.
4. **Three rounds is the limit.** If round 3 finds something that blocks, stop.
   The maintainer picks: one more round, a smaller PR, a merge with the limit
   written down, or no merge.

A merge of main with no conflicts needs no new round, and neither does a change
from the first row of the table. Any other commit does.
