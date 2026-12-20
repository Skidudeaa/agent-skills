"""Append one comparison to a private Markdown log or tally the owner's ratings."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import sys


LOG = Path.home() / ".local/state/unreasonable/outcomes.md"
RATINGS = ("better", "same", "worse", "unclear")
VERDICT = "- **Your call** "
HEADER = (
    "# Unreasonable outcomes\n\n"
    "To rate a run, replace `pending` on its **Your call** line with "
    "`better`, `same`, `worse` or `unclear`.\n"
)


def one_line(value):
    value = " ".join(value.split())
    if not value:
        raise argparse.ArgumentTypeError("Give a value or explicitly mark it unmeasured.")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ("task", "move", "before", "after", "proof", "limit"):
        parser.add_argument("--" + field, type=one_line, required=True)
    args = parser.parse_args() if len(sys.argv) > 1 else None

    LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
    with os.fdopen(os.open(LOG, flags, 0o600), "a+", encoding="utf-8") as log:
        fcntl.flock(log, fcntl.LOCK_EX)
        log.seek(0, os.SEEK_END)
        if log.tell() == 0:
            log.write(HEADER)
        if args:
            now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            log.write(
                f"\n## {now} · {args.task}\n\n"
                f"- **Move** {args.move}\n"
                f"- **Before** {args.before}\n"
                f"- **After** {args.after}\n"
                f"- **Check** {args.proof}\n"
                f"- **Limit** {args.limit}\n"
                f"{VERDICT}pending\n"
            )
        else:
            log.seek(0)
            votes = Counter(
                line[len(VERDICT):].strip().lower() for line in log if line.startswith(VERDICT)
            )
            pending = sum(votes.values()) - sum(votes[key] for key in RATINGS)
            print(" · ".join([f"{votes[key]} {key}" for key in RATINGS] + [f"{pending} pending"]))
    print(LOG)


if __name__ == "__main__":
    main()
