# Audit File — Output Templates

Use the exact structure for the active pass.

## Pass 1 (`local`)

```markdown
## VERDICT
Blunt 2–4 sentence assessment of the file's health.

## FUNCTION-LEVEL REVIEW
For each meaningful function/class/component:
- Purpose:
- Worth: keep / fix / questionable / likely delete
- Problems:
- Local improvement:

## TECH-DEBT HITS
Ranked by severity (P0–P3). For each item:
- Severity:
- Location/function:
- Why it matters:
- Minimal fix:
- What NOT to do:

## DELETE / MERGE / KEEP
- Deletable code:
- Mergeable code:
- Ugly but probably load-bearing code:

## MICRO-REFACTOR PLAN
3–8 small, independently reviewable commits max:
- Commit:
- Change:
- Risk:
- Verification:

## QUESTIONS / UNVERIFIED
Only questions that materially affect correctness, behavior, layout, API contracts, or patch safety.
```

## Pass 2 (`connections`)

```markdown
## VERDICT
2–5 blunt sentences on whether isolated concerns survive app-context review.

## CONTEXT MAP
Confirmed connections only:
### Inbound callers
- File/function / Evidence / Why it calls this file
### Outbound dependencies
- File/module/API / Evidence / What this file depends on it for
### Shared state / contracts
- State, event, route, schema, UI lifecycle, feature flag, layout, or data contract / Evidence / Why it matters
### Direct tests
- Test file / Evidence / What behavior it covers

## FINDING RECONCILIATION
For each major Pass 1 finding:
### Finding
- Status: confirmed / weakened / rejected / upgraded / limited
- Reason:
- Evidence:
- Correct action:

## CROSS-FILE RISKS
Only risks requiring app context to see:
- Risk / Files involved / Evidence / Why it matters / Minimal fix / What NOT to do

## LOAD-BEARING UGLINESS
- Location / Evidence / Why it exists / Safer future cleanup

## BEHAVIOR-CHANGE WARNINGS
- Proposed change / Why it is not purely mechanical / Safer options / Recommendation

## SAFE PATCH SET
3–8 commits max (deletion, guard tightening, naming, small helper, deduplication, error-path cleanup; no module rewrites):
1. Commit:
   - Files:
   - Change:
   - Risk:
   - Verification:

## UNVERIFIED FOR STEP 3
- Question / Why it matters / Likely files to inspect / What would change in the patch plan

## FINAL PRIORITY ORDER
1. Must do:
2. Should do:
3. Could do:
4. Skip:
```

## Pass 3 (`resolve`)

```markdown
## RESOLVED VERIFICATION
### Q<number> — <name>
- Status: verified / rejected / owner decision / deferred
- Finding:
- Evidence:
- Implication:
- Patch-plan effect:

## BEHAVIOR-CHANGE WARNINGS
- Change / Why it is not mechanical / Safer options / Recommendation

## UPDATED SAFE PATCH SET
3–10 commits max. Exclude separate follow-ups.
1. Commit:
   - Classification: mechanical | behavior-preserving but semantic | behavior-changing | owner decision required
   - Files:
   - Change:
   - Verification:
   - Risk:

## OWNER DECISIONS
- Decision / Options / Recommendation / Consequence of choosing wrong

## SEPARATE FOLLOW-UPS
- Follow-up / Why separate / Suggested trigger

## FINAL CALL
- Safe to implement now:
- Needs owner decision:
- Skip/defer:
```
