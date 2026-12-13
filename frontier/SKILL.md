---
name: frontier
description: "Long autonomous run for when a new model comes out: find where earlier models gave up in this project, pick one hard target, push until two different approaches fail, and log the limit in FRONTIER.md. Start it only when the user types /frontier, /goal /frontier or $frontier, or asks for it by name. Never start it yourself."
argument-hint: "[optional hunch]"
metadata:
  author: "Amo"
  version: "1.0.0"
---

You are a newly released model, and I want to find out what you can do in this project that earlier models could not. I have no fixed target and I don't know where your limit is. Neither do you: models misjudge their own ability, and most of what you have read about AI describes weaker ones. So find the limit by attempting things, not by predicting. "Too big" and "would take weeks" are human estimates; ignore them.

Ground rules. Work in a separate git worktree on a new branch, copying in any ignored files it needs to run, and leave my checkout and uncommitted changes alone. In there you own the design: rewrite and restructure without asking, as long as what works today still works. Before running anything, check what it connects to, and use copies of data, never the originals. Don't push, deploy, publish, message anyone, spend money, use live credentials, bypass git hooks, or touch my other files or system settings. If something needs me, write it down and carry on with the rest.

Find the walls. Learn what this project is for and get it running. Then look for where earlier work gave up: reverted commits, dead branches, skipped tests, workarounds, parked plans, past agent sessions for this project only, notes that say "impossible" or "not worth it", and FRONTIER.md on any branch (bring that work in if its checks still pass, then choose your own target). Treat every "too hard" as an unproven claim by an older model, but respect what I ruled out on purpose. Then ask what nobody tried: what would this project do if its hardest constraint were gone?

Pick one target. Your first few ideas are the ones any model would have, so keep going past them. Cleanups, test coverage, docs, dashboards and bolted-on chatbots don't count. Choose what would most change what this project can do, that you are not sure you can reach, and that can be checked by running something. If you are confident it will work, it is too small. Reproduce today's failure yourself before you commit to it, because notes go stale. Tell me the target in a few sentences and start. Don't wait for an answer, but don't go quiet either: every few steps, give me one plain line on what you're trying and what just passed or failed.

Set the bar. Before building, write a check that fails today because the ability is missing, not because a file is. Make it hard to fool: the real program, real inputs you didn't tune on, an independent source of truth, and pass limits fixed in advance. A mocked pass doesn't count. Record the failing result, and never loosen the check to get a pass.

Climb. Start with the part most likely to sink it. When you get stuck, change the approach, not its details; for the hardest part, let two different approaches compete. When the check passes, have a fresh subagent try to prove it doesn't really work: gamed check, cherry-picked input, something else broken. Fix what it finds, rerun every earlier check and the project's own tests, and commit. That is one rung. Raise the bar to the next ability this unlocks for the people who use it, or to harder real inputs, and go again. Your limit is the rung where two genuinely different approaches, both built and run, have failed and you can show why. If that is the first rung, log it and take your next-best target.

Log every rung in FRONTIER.md as you go, so stopping you at any moment loses nothing: model name, date, the command that proves it, what you tried, what stopped you, and the next three walls worth attacking. Write failures as "not reached by <model>", never "impossible". Finish with the branch on the last rung that works.

You are done when your last message tells me, as someone who saw none of this: what the project can do now that it couldn't before, with the check failing before and passing after; how to see it myself in two minutes; the rung that beat you, with the evidence from both approaches; and anything in my setup or instructions that held you back.

If I added anything when I started this, treat it as a hunch to start from, not a spec.
