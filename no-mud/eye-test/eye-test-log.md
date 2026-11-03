# Eye-test log

Can an agent be trusted to judge UI color and contrast from screenshots? One row per blind round (`make_round.py`, scored with `SCORE_SHEET.md`).

Pass rule (from the plan review):
1. Calibration comes first. The agent must be above chance at 10 dE before any page score counts: 3/3 at dE 20, 3/3 at dE 0, 3/3 at dE 10 (a guesser manages 6/6 on the dE 0 and 10 swatches once in 64).
2. Pages pass at >= 5 of 6 flaws found and 0 false alarms on the two clean copies.

A model that fails calibration, or the page rule, does not get to approve color or contrast by eye. Rerun with a new round after any model change.

| date | model id | calibration hits 0 / 5 / 10 / 20 dE (of 3 each) | page hits (of 6) | misses | false alarms (of 2 clean) | pass? | notes |
|---|---|---|---|---|---|---|---|
| | | | | | | | |
