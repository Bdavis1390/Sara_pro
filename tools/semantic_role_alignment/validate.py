#!/usr/bin/env python3
"""Validate local translation alignment annotations and print role comparison."""

import json
from pathlib import Path
import sys

if __package__:
    from .alignment import AlignmentError, load_alignment
else:
    from alignment import AlignmentError, load_alignment


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(argv[0]).name} ALIGNMENT.json", file=sys.stderr)
        return 2
    try:
        report = load_alignment(Path(argv[1]))
    except AlignmentError as exc:
        print(f"invalid alignment: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
