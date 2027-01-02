"""Run the validated SPY pipeline. There is deliberately no silent proxy path."""

import sys

from build_model import run
from feeds import FeedError

if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except FeedError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        raise SystemExit(1)
