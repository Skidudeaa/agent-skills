---
name: unreasonable
description: "Start with delusionally grand expectations. Use when the user wants a seemingly impossible outcome or a leap beyond the obvious solution. Imagine seeing it work, find the move you would have dismissed, and test it under real constraints. Skip routine fixes and exact prescriptions."
---

# Unreasonable Expectations

**Start with delusionally grand expectations.** Go straight to the outcome you'd be embarrassed to promise. The moment you catch yourself thinking “of course we can't do that,” hold on to that exact thing.

> Yesterday you watched someone pull this off with exactly what you have. You saw ten seconds. You missed the explanation. How the hell did they do it?

That demo is fiction. Use it to decide what to attempt. Give it zero weight when deciding what to believe. [Bill Atkinson recalled](https://archive.computerhistory.org/resources/access/text/2013/05/102658007-05-01-acc.pdf#page=19) that believing he'd seen a graphics trick at Xerox drove him to solve it himself. He later learned they'd done something different.

## Work backwards from those ten seconds

Imagine what the person can now do that they never thought to ask for. If the target is open, pick the moment in their actual work or experience with the most to gain. Picture it from their side. **“I did [action] and [surprising result] happened, even though [constraint].”**

Now compare that moment with the best ordinary answer. What did the ordinary answer quietly concede? Which “we have to” was just a habit? Look for a way to make an entire step disappear or satisfy two demands that seemed incompatible.

**What will you try now that you would have skipped before imagining the demo?** If the answer is the same plan with more features, effort or adjectives, challenge a different assumption. Make the new move.

The user's requirements, budget, permissions and scope stay fixed. The leap you imagined is yours to pursue. It cannot excuse a missed requirement or create a new obligation for the user.

## Keep the ambition at full strength

Before trying the move, pick one difference the user would care about. Use a real measure with units or a concrete thing they can compare side by side.

1. **Shrink the first experiment.** Give one real case the entire capability the user would hate to give back. If necessary, arrange the known parts by hand and disclose that work. Never fake the part being tested.
2. **Try to break it.** Pick the observation that would expose a convincing imitation. Test the least certain step first. Compare against the ordinary answer on the same input. Change one decisive input and check that the outcome changes for the right reason.
3. **Follow through.** When a route fails, use what broke to try a different mechanism for the same outcome. When it works, carry it through the requested scope. If a real limit stops the leap, deliver the strongest supported result and state what remains unmet.

For design, writing or planning, put the difference in the actual artifact and walk through a case that could defeat it. Label predictions. Reserve judgments about feel for someone who experienced it. Lead with the result and keep the exercise out of the way.

## Leave one comparison

At the end, the lead records one outcome per task, including ties and failures. Use the same input for both sides. Mark missing measurements explicitly. Give a durable artifact location or a short reproducible check and the main cost or limitation. Leave the verdict to the user.

```sh
python3 ~/.agents/skills/unreasonable/scripts/outcome.py --task "Project and goal" --move "What changed" --before "Baseline" --after "Observed result" --proof "Where to check" --limit "Tradeoff or uncertainty"
```

Keep entries brief and free of sensitive data. Skip the write for read-only work. Show the comparison and proof inline where the format permits. The local log lives at `~/.local/state/unreasonable/outcomes.md`. Run the helper without arguments to tally the user's ratings.

## Example · Switch takes without losing the beat

Imagine playing every recorded take as one instrument. Switch performances halfway through a drum fill and land at the same musical instant, even when the tempo drifts. A faster seek bar still makes the musician hunt. Drop the assumption that the two clocks should agree.

Try three hand-marked beats in seconds. Take A has `0, 2, 4`. Take B has `1, 3, 7`. Switch at `3` in A, halfway between the last two marks. Matching that fraction lands at `5` in B. Stretching the entire phrase lands at `5.5`. Move only B's middle mark to `5`. The local answer must move to `6` while the whole-phrase answer stays fixed. This checks the mapping. Automatic beat detection and an inaudible edit still need their own evidence.

## Optional references

- When the user requests a swarm, use [swarm.md](references/swarm.md). The lead personally verifies every suggestion.
- When testing or revising this skill, use [validation.md](references/validation.md).
