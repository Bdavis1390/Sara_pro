#!/usr/bin/env python3
"""Run deterministic diagnostics on a local corpus manifest."""

import json
from pathlib import Path
import sys

if __package__:
    from .harness import HarnessError, load_manifest
else:
    from harness import HarnessError, load_manifest


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {Path(argv[0]).name} MANIFEST.json", file=sys.stderr)
        return 2
    try:
        report = load_manifest(Path(argv[1]))
    except HarnessError as exc:
        print(f"invalid benchmark manifest: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
