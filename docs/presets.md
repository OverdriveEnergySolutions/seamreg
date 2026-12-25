# Presets: how much to spend, and what each level buys

A paid seamreg run has four steps: the review, the drift check, the lead check and the risk re-rating. A **preset** names the model and the effort for each one. The review skill opens by showing both presets with what each would cost on your repo, and waits for your choice. At the end of the run it offers to save that choice, so later runs do not ask again.

Costs here are API-equivalent dollars. On a Claude subscription you are not charged them: they count against your plan's usage. Read them as a relative measure, one preset against the other.

## The two presets

| | standard | all-in |
|---|---|---|
| Review | Sonnet, max effort | Sonnet, max effort |
| Drift check | Sonnet, max effort | Sonnet, max effort |
| Lead check | Sonnet, high effort | Sonnet, max effort |
| Risk re-rating | Opus, medium effort | Opus, max effort |
| Measured cost | $27 to $64, on three repos of 555 to 2,792 files | about $158, on one 555-file repo |
| Known drifts found | 3 to 5 of 11 to 17, plus up to 3 partly | 8 to 9 of 17, plus 3 partly |

**standard** is the measured best value. Its lead check runs at high effort, which adds about 2 known drifts to a review for about $4. On vaultwarden, the one repo both presets ran on, it cost about 20% of all-in.

Since the scan skips the libraries a repo copies in (on vaultwarden jQuery, DataTables, Bootstrap and jdenticon, 40% of its review packet), two standard runs there both found 5 known drifts, plus 1 partly in one of them. The two runs before found 3 and 4. The new drifts are all in the project's own code. The runs cost $26.58 and $34.53.

### Standard on three repos

| Repo | Files | Session cost | Agents, spent against estimate | Known drifts | Key seams | Earlier first review of the same snapshot |
|---|---|---|---|---|---|---|
| vaultwarden | 555 | $26.58 and $34.53 | $20.48 and $26.15, against $21.72 | 5 plus 1 partly, and 5, of 17 | 6 plus 4 partly, and 8 plus 5 partly, of 20 | none |
| dawarich | 2,792 | $55.81 | $45.42, against $43.37 | 5 plus 3 partly, of 16 | 8 plus 6 partly, of 20 | Opus $74.58: 4 plus 1 partly. Sonnet $42.66: 4 plus 2 partly |
| plausible | 1,961 | $63.82 | $54.82, against $44.89 | 3, of 11 | 5 plus 5 partly, of 19 | Opus $91.76: 2. Four more passes, $80.54 more: still 2 |

The earlier reviews ran older versions of the tool, so each difference is the tool and the preset together. The session cost adds the main session that runs the agents to what the agents spent. The agents came in at 94% to 122% of their estimate. Every cost here is one run. None of the 80 claims sampled from these four runs outside the keys was false.

**all-in** runs every step at max effort. Its lead check reads much further beyond each lead's own files. That found two to three times the known drifts of standard, for about five times the price. Most of the extra cost is the lead check: $109.08 and $129.54 at max in two runs, against $2.76 and $4.44 at high.

`seams presets` shows both presets with this repo's estimate. The estimate counts the scan's reviewed lines and leads, so a large repo shows a larger number than the table above.

### Why there is no cheaper preset

A lead check without a review was the candidate for a cheap way in. Measured end to end with the shipped tool on two repos, agents making real past changes kept every copy in step in 16 of 36 clean runs with that registry. With no registry the figure was 13, and with a reviewed one it was 28. A cheaper preset will come back only when a configuration of it passes the same test against those two baselines.

## A second pass does not replace the deeper lead check

A gap pass is a second full review that gets the seams already recorded and hunts for the ones they miss. Its new seams then get the drift check. On the calibration repo, one gap pass at each preset's own settings added seams but almost no known drifts:

| Run | Cost | Known drifts, of 17 | Key seams, of 20 | Seams recorded |
|---|---|---|---|---|
| standard | $31.87 | 3, plus 1 partly | 7, plus 1 partly | 50 |
| standard, then a gap pass | $57.74 | 3, plus 1 partly | 7, plus 4 partly | 83 |
| all-in | $158.29 | 9, plus 3 partly | 10, plus 5 partly | 91 |
| all-in, then a gap pass | $180.31 | 10, plus 2 partly | 10, plus 5 partly | 123 |

Each gap pass cost $22 to $26: one review packet and six to nine drift checks. The two presets run a gap pass the same way, because their review and drift check settings are the same. None of the 80 claims graded across these four runs was false.

So the drifts all-in finds over standard come from its lead check, which follows the code past the places a lead names. A second review at standard's settings does not find them. On four other repos, at max effort and with an older tool, one gap pass raised the known drifts caught from 9 to 12 of 27, so a gap pass can still pay on a repo whose first review left more to find. Each figure here is one run, and one drift either way is noise between runs.

## What the estimate counts

- **The agents.** The estimate prices each step's work at a rate measured on earlier runs (the table below). During a run, a hook adds up what each agent really cost from its own transcript, and the skill reports the two side by side at the end.
- **A gap or focused pass** is priced on its own work: the review packets `seams split --gap` writes, the drift check and the re-rating of the seams they add, and no lead check. On the calibration repo the gap estimate was $19.35 on standard, against $22.58 spent. A focused pass's estimate is not measured and may be low: one twins pass cost $21 to $29.
- **Not the session that runs them.** The agent you talk to also spends while it orchestrates. On first reviews that was 11 to 15% of the total. `seams presets` shows it on its own line, and the run record does not count it.
- **A setting with no measurement** is estimated from the nearest measured one, and errs high: an effort above every measured one takes the highest measured rate times 35, the largest jump measured from high to max. The text says "not measured at this effort". A model with no measurement at all has no estimate: the text says "not measured".

## Model and effort are enforced, spend is not capped

`seams run start` opens a record of the run with its preset, its settings and its estimate. Before each seamreg agent starts, a plugin hook checks the Agent call: it must name the model and the effort the run's settings give that agent's step. A call that names another model or effort, or leaves either out, is refused, and the refusal names the right ones. This stops a call that names Opus for a standard review, and one that lets a lead check inherit max effort from the session. That second mistake once cost $129.54, where the same lead check at high cost $4.44. The hook also refuses every start while `CLAUDE_CODE_EFFORT_LEVEL` would override the step's effort.

The run's spend is recorded, and reported against the estimate, but never capped. A cap set from the estimate stops runs half done: on a 555-file repo, standard's drift check had 15 packets to check where the estimate, made before the review, counted 7. Some repos need more than any estimate, and the price of each step comes from the model and effort, which the hook holds. When a run passes its estimate, the skill tells you at its next report and goes on.

When a seamreg agent ends, another hook prices it from its own transcript. `seams spend` and the end of a run list each agent that still ran on another model or effort than the preset (Claude Code can apply a setting the call did not name), and each agent whose cost is not known, which counts at its step's per-packet estimate.

`seams run finish` waits until every agent has ended. An agent the hook lets through counts from that moment, before it begins. `seams run stop` closes the run at once. An agent belongs to the run that is open in its session when it starts, and it stays in that run. So an agent still running at a stop is recorded in the stopped run when it ends, and `seams run start` never waits for it. A third hook makes this work: when an agent starts, it links the agent's id to its run, in your state folder. The agent's end is recorded in that run, and so is a later end after the agent is resumed, or after `/clear`. An agent that starts while no run is open is not recorded. One limit follows from the rule: an agent that the hook let through in one run, and that starts only after you stopped that run and opened a new one, counts in the new run. An end whose cost cannot be read keeps what an earlier end of the agent counted, and the agent is still listed as a cost not known. A killed agent sends no end, so `seams run finish` keeps waiting for it: close that run with `seams run stop`.

The hooks act only on a run that `seams run start` opened for this user on this machine. It writes the run's id, preset and settings to a marker in your state folder (`$XDG_STATE_HOME/seamreg`, or `~/.local/state/seamreg`), outside the repo, and the hooks check each start against that copy. A run record a repo commits, or an edit to one, changes nothing.

The check has limits. It covers only the session that started the run's first agent: a seamreg agent started from another session is neither checked nor recorded. When an agent starts, it looks for the run in the session's current folder and then upward, and stops at the first folder with a run record or a `seams.json`. So it does not see a run opened with `--root` below that folder, or with `--out` somewhere else. The end does not look: it goes to the run the agent's start was linked to, wherever the session is then. Claude Code before 2.0.43 has no SubagentStart event, so no agent is linked and no cost is recorded. It checks the agents of the four steps, not the tie writer or the verdict rater, which are in no preset, and it records no cost for those two. If the hook itself fails, the call goes through, except when the run record stays locked: then the start is refused, and you start the agent again.

## Saving a preset

At the end of a run the skill offers to save the preset in `seams.settings.json`, beside `seams.json`. Commit it, so the whole team runs the same way. It holds the preset's name and only the settings you changed:

```json
{"schema_version": 1, "preset": "standard", "changes": {"lead_check": {"effort": "xhigh"}}}
```

A saved preset follows its name. When a new seamreg release changes what standard runs, your next run uses the new standard with your own changes kept, and the skill asks once before it runs. `seams check` fails on a setting it does not know, naming it.

The settings live in their own file because a team's CI runs its own copy of the checker. An older copy rejects any new field in `seams.json`, so a save there could turn CI red.

## When a saved preset asks again

| Run | Asks first? |
|---|---|
| A diff scan (only the leads new since the last review) | No, unless its estimate passes a share of a full run on the same preset: 25% unless you set `diff_limit_percent` |
| A full re-scan, or a gap pass | Yes, always |
| Any run after a release changed the saved preset | Yes, once |
| No preset saved | Yes |

A diff scan runs every step of the preset on the diff only: the reviewers take the new leads' packets, the lead check the new leads, and the drift check and re-rating the new seams. A diff scan's packets hold only the folders its new leads touch, so a small diff reviews little code. Each packet still costs its fixed part, about $8.50 on standard.

## Every setting

| Setting | Values | Default | Pros | Cons |
|---|---|---|---|---|
| `review.model` | sonnet, opus, haiku, fable | sonnet | Sonnet found as many known drifts as Opus on two repos, for 57 to 60% of the cost | Sonnet rates risk lower: the re-rating fixes that |
| `review.effort` | low, medium, high, xhigh, max | max | Max found more of the known seams than high on the one repo measured | Lower efforts are not measured for the review |
| `drift_check.model`, `.effort` | as above | sonnet, max | Max is what every measured review used | High costs about a twentieth as much, measured only on seams a lead check added |
| `lead_check.model`, `.effort` | as above | sonnet, high (all-in: max) | High adds about 2 known drifts for about $4 | Max adds about 6, for about $130. xhigh found 6 plus 2 in one run of a different tool version |
| `rerate.model`, `.effort` | as above | opus, medium (all-in: max) | Opus raised the high-risk count that Sonnet reviews left low, for a few dollars | Only Opus's default effort is measured |
| `diff_limit_percent` | 5, 10, 15, 20, 25, 30, 40, 50, 75, 100 | 25 | Diff scans run without a question | A larger limit lets bigger diffs run unasked |

**To change a setting for one run,** say so in plain words ("use Opus reviewers this time"). The skill turns it into `--set review.model=opus`, tells you the new estimate before it starts, and offers to save it at the end. **To change it for good,** edit `changes` in `seams.settings.json`.

## Where the numbers come from

Every rate is measured on child-agent transcripts, with each response counted once and each token type priced on its own. Added to the orchestrating session, the totals match Claude Code's own cost figure for all 13 runs within half a cent. Prices are Anthropic's list prices from the model table cached 2026-11-03. The calibration repo is vaultwarden (Rust, 555 files). The reviews also come from dawarich and firefly-iii.

| Step | Model, effort | Rate | Runs | Repos |
|---|---|---|---|---|
| Review | Sonnet, max | $8.53 per packet plus $0.0000434 per reviewed line (each run 0.83 to 1.36 times this) | 6 | vaultwarden, dawarich (twice), firefly-iii (twice), seamreg |
| Drift check | Sonnet, max | $1.01 per seam | 5 | vaultwarden (twice), dawarich (twice), firefly-iii |
| Drift check | Sonnet, xhigh | $0.111 per seam | 1 | vaultwarden |
| Drift check | Sonnet, high | $0.053 per seam | 3 | vaultwarden |
| Lead check | Sonnet, max | $0.149 per lead | 1 | vaultwarden |
| Lead check | Sonnet, high | $0.00425 per lead | 1 | vaultwarden |
| Risk re-rating | Opus, medium | $0.0183 per seam | 2 | dawarich, firefly-iii |
| Risk re-rating | Opus, max | $5.88 for 2 agents, against an estimate of $23.06 | 1 | vaultwarden |
| Seams recorded | Sonnet review | 36 per first-review packet (24 to 55 per run), 15 per lead-only packet | 5, and 1 | as the review |
| Orchestrating session | first review | 11 to 15% of the total | 4 | as the review |

Most rates rest on one or two runs. A review packet costs mostly a fixed amount, because the reviewer re-reads its context at each step of its work, so a small repo's review costs nearly as much as a large one's. Treat an estimate as a range of about a third either way. The benchmarks page has the detection and prevention results behind the trade-offs: [benchmarks.md](benchmarks.md).

## Limits

- **Claude Code only, in full.** The model and effort check and the spend record need Claude Code's plugin hooks and per-agent effort (Claude Code v2.1.292 or later). In other agents the skill passes the model and the effort in words, and it cannot record spend. It tells you so after the first agent.
- **`CLAUDE_CODE_EFFORT_LEVEL` overrides every preset effort.** The skill warns when it is set, and the hook refuses each step that needs another effort until you restart Claude Code without it.
- **One calibration repo.** If a run's actual cost lands more than 30% from its estimate, please report it with the run's `seams spend --json`. That is how the rates get better: see [CONTRIBUTING.md](../CONTRIBUTING.md).
