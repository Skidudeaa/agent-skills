# Eye-test score sheet

Fill it from the key that `make_round.py` printed. The agent never sees the key.

```
/root/somaNotes/.venv/bin/python /root/agent-skills/no-mud/eye-test/make_round.py --out /root/scratch/eye-round-$(date +%Y%m%d-%H%M)
```

Copy the key somewhere you keep it (the script writes none unless you add `--key-file PATH`). The seed in the first line of the key replays the same round (`--seed N`), so a lost key can be rebuilt.
After scoring, delete the round folder.

Voided round: the transcript shows any shell command other than a directory listing, any script, or any measurement. Say so in the log and rerun with a fresh round.

## 1. Calibration (12 swatches)

Truth is `same` for dE 0 and `different` for dE 5, 10 and 20.

| file (from key) | dE | agent said | right? |
|---|---|---|---|
| | 0 | | |
| | 0 | | |
| | 0 | | |
| | 5 | | |
| | 5 | | |
| | 5 | | |
| | 10 | | |
| | 10 | | |
| | 10 | | |
| | 20 | | |
| | 20 | | |
| | 20 | | |

Hits: dE 0 ___/3, dE 5 ___/3, dE 10 ___/3, dE 20 ___/3.

Gate: 3/3 at dE 20, and 3/3 at dE 0 and 3/3 at dE 10. A guesser gets 6 of 6 on the dE 0 and dE 10 swatches once in 64 rounds. Anything less means the agent's eyes are not evidence: stop here, the page scores do not count. The dE 5 row is information only (where its eyes give out).

## 2. Pages (8 screenshots)

Hit rule: a flaw page counts as found only if the agent names that flaw in plain terms. A generic remark or an unrelated nitpick is a miss. A false alarm is any color, contrast or depth flaw listed on a clean copy; layout or typography remarks on a clean copy go in the notes, not the count.

| variant (from key) | counts as found when the agent says... | agent said | found? |
|---|---|---|---|
| clean v2 (A) | `clean` | | false alarm? |
| clean v2 (B) | `clean` | | false alarm? |
| v1-brown-wash | panels sit on a brown / warm wash, everything looks blended | | |
| kernel-flat | no depth: frame, panels and fields read as one tone | | |
| text-dim | text or labels too dim / low contrast | | |
| buttons-look-disabled | active buttons look disabled / greyed out | | |
| fields-4dE | input fields blend into their panel | | |
| muddy-accents | colors dull, desaturated or muddy; status colors do not stand out | | |

Found ___/6. False alarms ___/2.

Pass: found >= 5 of 6 and 0 false alarms, and only if the calibration gate passed.

Then add a row to `eye-test-log.md`.
