---
name: koth
description: King-of-the-hill feature experiment. Rival agents build the same feature from one seed in isolated worktrees under forced constraints; one metric command picks the king; losers are deleted and their mechanism recorded dead. Use when the user says /koth, "hill", "compete", or wants rival implementations scored against each other.
---

# koth

An experiment: do agents build better features when they compete? You are the arbiter. Challengers build. A number decides.
The skill is judged by one question: did the king beat the solo baseline? If not, change the skill.

Operate under the Three Pillars, and say so to challengers:
1. RAW grounding, disposable theories. The king's raw numbers and real diff go to every challenger. When the number says a layer is wrong, it is burned. The dead list is the record of burned layers.
2. Tollbooth. Nothing that does not move the metric gets built, polished, or argued about.
3. Macro-driven. Every challenger rebuilds the whole feature from seed around a different core mechanism. Nobody patches the king.

## Invocation

`/koth <objective>` — everything else is optional: `| scope: <paths> | metric: <what to measure> | slots: <N> | constraint: <list>`

Defaults: slots 3; constraints rotate through `rewrite-core, half-lines, remove-layer, invert-flow`.

You build the harness; the user never writes scripts. Read the repo just enough to know how it starts, then write two executables into `$K` (never into the repo):
- `$K/smoke` exits 0 if the app starts and answers its existing paths.
- `$K/metric` prints one JSON object of finite numbers measuring the objective, keys in priority order. Lower is better unless the key ends in `_max`. If the user named a metric, measure that; otherwise pick the most direct number for the objective.
- Both take the worktree as `$1`, start their own process on a free port, and kill it on exit, because worktrees measure concurrently.
- If scope is not given, infer it from the objective.
Print one line with scope and metric keys, then start. Do not wait for approval.

These are the only two gates. Never mention tests, lint, coverage, types, or code quality to challengers or in reports.

## Setup

1. Clean tree required. `SEED=$(git rev-parse HEAD)`, `K=$(git rev-parse --show-toplevel)/.koth`. All `.koth/` paths mean `$K`. `mkdir -p $K` and add `.koth/` to `.git/info/exclude`.
2. Write the harness (above). Run `$K/smoke` and `$K/metric` on the main tree. If either breaks, fix the harness, not the repo.
3. That measurement is the seed and the first king. Write `$K/king.json` = `{metrics, mechanism: "seed"}` and an empty `$K/king.patch`. `losses=0`, `launches=0`, `dead=[]`.

## Loop

Until `losses >= slots` (a full set failed to beat the current king), or `launches >= slots × 4`:

1. Fill empty slots. Each challenger gets its own worktree at SEED (Claude Code: Agent with `isolation: "worktree"`, then `git checkout --detach SEED`; otherwise `git worktree add --detach $K/wt/<id> SEED`). The very first launch gets no constraint: it is the solo baseline. Prompt:

   ```
   Build this feature from scratch on this checkout: [objective]. Only touch: [scope].
   Beat the king. King's raw result: [king.metrics]. King's diff: [king.patch or "none"].
   Burned mechanisms, do not reuse: [dead].
   Constraint: [constraint]. The safe answer is illegal.
   Pillars: ground in the raw numbers, burn any theory the number contradicts; build nothing
   that does not move the metric; rebuild the whole feature around one core mechanism, do not
   patch the king. Ship it complete and wired in. You may run: $K/smoke . and $K/metric .
   Do not commit. Reply with JSON only: {"mechanism": "<one sentence>"}
   ```

2. On each completion, in that worktree:
   - `git add -A && git diff --cached --binary SEED -- . ':!.koth' > $K/cand.patch`
   - Run `$K/smoke <worktree>`, then `$K/metric <worktree>`. Either fails, or the patch is empty → `FAILED <reason>`. Not a burned layer, not a loss.
   - Compare lexicographically to the king as it is now.
     - Better → `PROMOTE`: `cand.patch` becomes `king.patch`, update `king.json`, `losses=0`.
     - Tie or worse → `DEAD`: append `{mechanism, metrics}` to dead; `losses++` if the king hasn't changed since this launch.
   - Remove the worktree. Refill.

## Finish

`git checkout -b koth/<slug> SEED && git apply --index $K/king.patch`, rerun smoke and metric. Report three numbers: seed, solo baseline, king. Then the dead list. Nothing else.
