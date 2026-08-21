# Feature Forensics Evidence Playbook

Load this reference only when running `feature-forensics`. Adapt commands to the repository and shell; do not invent paths or flags. Prefer the host's code-search and file-reading tools when they are better than shell output.

## 1. Establish scope and coverage

Capture the repository and working-tree state without changing it:

```bash
ROOT=$(git rev-parse --show-toplevel)
git status --short
git branch --show-current
git remote -v
git worktree list
git log -n 30 --date=iso-strict \
  --format='%h %ad %an <%ae> %d %s'
```

Record what history is actually available: local branches, remote-tracking refs, tags, stashes, reflogs, worktrees, transcript roots, retention limits, and missing periods. Check every sibling worktree for uncommitted feature work (`git -C <worktree> status --short`); a parallel agent's dirty worktree is invisible to every ref-walking command below. Existing remote-tracking refs are evidence; fetch only when freshness matters and network/ref mutation is allowed.

Search current code from the live entry point outward. Prefer the repository's search/index tool; a portable fallback is:

```bash
git grep -n -I -e 'EXACT_ANCHOR' -- .
```

Start an anchor queue containing exact strings, symbols, route names, schema/config keys, prompt/model IDs, filenames, test names, and user phrases. Add every historical alias or rename discovered below.

## 2. Git history: use complementary views

No single Git command is sufficient. Path history, pickaxe search, blame, full-history traversal, refs, and session evidence answer different questions.

### Path lineage and renames

`--follow` works for one path and follows renames. Pair it with an all-ref full-history view because merges and deleted paths can otherwise disappear:

```bash
git log --all --follow --date=iso-strict --format=fuller \
  --name-status -- path/to/file

git log --all --full-history --date=iso-strict --format=fuller \
  --name-status -- path/to/file
```

For a renamed feature, repeat with every old and new path. Search directories only after identifying likely files; directory history is noisier.

### Semantic history: additions, removals, and replacements

Use exact-string pickaxe first, then regex diff search. These find deleted or moved behavior that current-tree search and blame cannot:

```bash
git log --all --date=iso-strict --format=fuller \
  -S'EXACT_ANCHOR' --pickaxe-all -p

git log --all --date=iso-strict --format=fuller \
  -G'REGEX_FOR_BEHAVIOR' --pickaxe-all -p

git log --all --extended-regexp --regexp-ignore-case \
  --grep='feature-name|old-name|user-phrase' \
  --date=iso-strict --format=fuller
```

Derive short anchors from the current diff, historical output, or fix description. Broad prose queries create noise; exact output fragments, identifiers, config keys, and schema fields usually recover the useful candidate set.

### Line and function provenance

```bash
git blame -w -M -C -C -- path/to/file
git log -L :function_name:path/to/file
```

`-M/-C` helps trace moved/copied lines. `git log -L` depends on language/userdiff support. Blame cannot explain deleted/replaced lines; use `-S`/`-G` and diffs for those.

### Inspect a candidate state

```bash
git show --format=fuller --stat --summary <commit>
git show <commit> -- path/to/relevant/file
git show <commit>:path/to/file
git diff --find-renames --find-copies <old> <new> -- relevant/paths
git diff --word-diff=porcelain <old> <new> -- output/or/config/path

git branch --all --contains <commit>
git tag --contains <commit>
git name-rev --name-only <commit>
```

`--format=fuller` separates author and committer identity/time. Do not translate identity into motive; rationale needs explicit evidence.

### Merge, rebase, and rewritten-series diagnosis

Compare first-parent history with full history. Use range-diff when a feature branch or patch series was rebased/reworked:

```bash
git log --first-parent --date=iso-strict --oneline --decorate <range>
git log --full-history --date=iso-strict --oneline --decorate <range>
git merge-base <old-tip> <new-tip>
git range-diff <base>..<old-tip> <base>..<new-tip> -- relevant/paths
git show --remerge-diff <merge-commit> -- relevant/paths
```

Look for a patch that vanished, changed ordering, lost a caller, or was resolved differently during a merge.

### Stashes, reflogs, unreachable objects

Use only when ordinary refs do not explain the work:

```bash
git stash list --date=iso
git reflog --all --date=iso
git fsck --no-reflogs --unreachable --no-progress
```

`git fsck` here is read-only. Do not use `--lost-found`, reset refs, or restore objects during the evidence pass.

## 3. Find adjacent code the current architecture hides

Feature regressions often originate in files whose names no longer mention the feature. Rank files that co-changed in confirmed feature commits:

```bash
FEATURE_COMMITS='<sha1> <sha2> <sha3>'
for c in $FEATURE_COMMITS; do
  git diff-tree --root --no-commit-id --name-only -r "$c"
done | sed '/^$/d' | sort | uniq -c | sort -nr
```

Inspect recurrent satellites outside the current call graph: defaults/config, serializers, schemas/migrations, prompts/model routing, caches, feature gates, dependency/build files, fixtures/snapshots, and upstream/downstream callers. Co-change is a lead, not proof.

## 4. Search coding-agent session history

Use the platform's native session selector first; direct transcript search is faster when there are many sessions. Search by absolute repo path, anchors, old aliases, filenames, branch names, commit SHAs, exact user phrases, and error/test output. Include main and subagent histories.

Never dump entire transcripts into the dossier. Extract only relevant turns and note session coverage. Local transcripts may contain source, secrets, paths, and personal material.

### Claude Code

```bash
claude --resume
claude -r <session-id-or-name>
```

Claude Code's documented local transcript root is `~/.claude/projects/`; each project directory is named by munged working directory (`/root/myrepo` → `-root-myrepo`), so scope the search to the matching project directory before sweeping all projects. Subagent JSONL files live under the matching session's `<session-id>/subagents/` directory. Default cleanup can remove older transcripts, so record the earliest/latest matching session and any retention gap.

```bash
rg -l -i -F -e "$ROOT" -e 'EXACT_ANCHOR' -e 'OLD_ALIAS' \
  --glob '*.jsonl' ~/.claude/projects
```

### Codex

```bash
codex resume
```

Resolve `CODEX_HOME` from the environment/config; the default is commonly `~/.codex`. Inspect only paths that exist for the installed version, such as `history.jsonl` (prompt history) and `sessions/` or `archived_sessions/` (full transcripts, commonly `sessions/YYYY/MM/DD/rollout-<timestamp>-<uuid>.jsonl`). Do not assume a layout without checking.

```bash
CODEX_ROOT=${CODEX_HOME:-$HOME/.codex}
rg -l -i -F -e "$ROOT" -e 'EXACT_ANCHOR' -e 'OLD_ALIAS' \
  --glob '*.jsonl' "$CODEX_ROOT"
```

### Kimi Code CLI

```bash
kimi --session
# During a session: /sessions
# Human-readable export: /export-md /path/to/session.md
```

Kimi stores sessions under `$KIMI_CODE_HOME/sessions/` (default `~/.kimi-code/sessions/`), grouped by working directory. Main-agent and subagent event streams live in each session's `agents/*/wire.jsonl`. Read them; do not edit them.

```bash
KIMI_ROOT=${KIMI_CODE_HOME:-$HOME/.kimi-code}
rg -l -i -F -e "$ROOT" -e 'EXACT_ANCHOR' -e 'OLD_ALIAS' \
  --glob 'wire.jsonl' "$KIMI_ROOT/sessions"
```

### Other evidence sources

When local sessions are absent or incomplete, search existing `JOURNAL.md`, project instructions/memory, design docs, terminal history, saved patches, editor local history, CI logs, deployment logs, and remote issue/PR discussions through the available provider tool. Label their coverage and reliability.

## 5. Extract session facts, then correlate

For each relevant session, capture:

- timestamp, session ID, cwd/repo, branch/worktree;
- exact user intent, corrections, acceptance, and rejected behavior;
- files/symbols/architecture discussed;
- approaches tried and why they failed or were abandoned;
- commands, test output, screenshots/artifacts, and deployment evidence;
- commit SHA or patch fingerprint;
- agent/model/tool version only when explicit;
- unresolved items and compaction/retention gaps.

Join sessions to Git using direct SHA references first, then branch/worktree, timestamps, file sets, exact diff fragments, commands, and output. Mark timestamp-only joins as inferred.

A useful pivot row has this shape:

```text
<time> <commit/ref/session> — intent | implementation/placement | outcome/why | author/agent/model | evidence/confidence
```

Inspect a small window around each hit: nearby commits and several transcript turns before/after. This is where rationale and failed alternatives usually live.

## 6. Execute historical states without disturbing current work

Use `git show` for inspection. When execution is necessary, create a temporary detached worktree outside the main checkout; never checkout/reset the user's active tree.

```bash
TMP=$(mktemp -d)
git worktree add --detach "$TMP" <commit>
# Run the smallest historical build/test/reproduction using that commit's documented environment.
git worktree remove --force "$TMP"
rmdir "$TMP" 2>/dev/null || true
```

Do not force modern dependencies/config onto an old snapshot and call the resulting failure evidence against the feature. Recreate the historical environment when practical; otherwise label execution unavailable.

Use bisect only with a deterministic property and known endpoints, preferably inside a temporary worktree:

```bash
git -C "$TMP" bisect start <bad> <good>
git -C "$TMP" bisect run <predicate-command>
git -C "$TMP" bisect log
git -C "$TMP" bisect reset
```

## 7. Drift mechanisms to test

- output text, formatting, ordering, rounding, nullability, or default changed;
- caller/callee signature or lifecycle changed while one side stayed stale;
- duplicate implementation diverged after copy/move;
- config, feature gate, environment, or deployment default changed;
- schema, migration, serializer, fixture, or client contract changed;
- prompt, model ID, provider, tool policy, temperature, context assembly, or parser changed;
- async ordering, cache invalidation, persistence, retry, or timing changed;
- dependency/runtime/compiler/build behavior changed;
- merge/rebase resolution omitted or altered a patch;
- working fix remained on a branch, stash, worktree, or unreachable commit;
- test/snapshot was updated to accept the regression;
- historical behavior was intentionally superseded and should not be restored.

The repair explanation must name the mechanism and the evidence that rules out the closest alternatives.
